"""
Documentary Visual Director (Pre-Stage 3 Shot Sheet Planner).

Designs every scene's shot composition, modality, cast/props, map focus, and
narrator placement in sequence with ±3-line story context *before* any image
prompt, Imperial Atlas map, or Stickadox animation is generated.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List, Optional

from app.core.stickadox_engine import VALID_EXPRESSIONS, VALID_POSES, VALID_PRESETS
from app.models.planning import StoryIntelligence
from app.models.scene import DirectorActor, DirectorShot, VisualScene
from backend.inference.engine import BaseInferenceEngine


VALID_SHOT_TYPES = (
    "cinematic_scene",
    "framed_archival",
    "stickadox_stage",
    "tactical_map",
    "parchment_card",
)


def build_cast_registry(story_intelligence: Optional[StoryIntelligence]) -> List[Dict[str, str]]:
    """Maps Stage 1 Bible characters to consistent Stickadox character rigs + locked descriptions."""
    registry: List[Dict[str, str]] = []
    if not story_intelligence or not getattr(story_intelligence, "characters", None):
        return registry

    for idx, ch in enumerate(story_intelligence.characters):
        if isinstance(ch, dict):
            name = str(ch.get("name") or ch.get("character_name") or f"Character {idx + 1}").strip()
            role = str(ch.get("role") or ch.get("archetype") or "").strip()
            desc = str(ch.get("appearance") or ch.get("visual_description") or ch.get("description") or "").strip()
        else:
            name = str(getattr(ch, "name", f"Character {idx + 1}")).strip()
            role = str(getattr(ch, "role", "")).strip()
            desc = str(getattr(ch, "appearance", "") or getattr(ch, "description", "")).strip()

        blob = f"{name} {role} {desc}".lower()
        if any(k in blob for k in ("narrator", "historian", "scholar")):
            preset = "scholar_historian"
        elif any(k in blob for k in ("mother", "wife", "queen", "empress", "princess", "lady", "woman")):
            preset = "woman_yellow" if idx % 2 == 0 else "scientist_bun"
        elif any(k in blob for k in ("king", "emperor", "khan", "ruler", "chief", "duke", "lord")):
            preset = "executive_suit"
        elif any(k in blob for k in ("warrior", "soldier", "knight", "general", "commander", "army", "horseman")):
            preset = "soldier_olive" if idx % 2 == 0 else "tommy_khaki"
        elif any(k in blob for k in ("boy", "child", "kid", "youth", "prince", "young")):
            preset = "student_casual" if idx % 2 == 0 else "protagonist_orange"
        elif any(k in blob for k in ("rival", "enemy", "elder", "guard", "betray")):
            preset = "guard_white_cap"
        else:
            preset = VALID_PRESETS[idx % max(1, len(VALID_PRESETS) - 1)]

        registry.append({
            "name": name,
            "role": role or "historical figure",
            "stickadox_preset": preset,
            "visual_lock": desc[:220] if desc else name,
        })
    return registry


class DocumentaryDirector:
    """Plans scene-by-scene DirectorShot blueprints aligned strictly to spoken narration."""

    @classmethod
    def direct_storyboard(
        cls,
        scenes: List[VisualScene],
        story_intelligence: Optional[StoryIntelligence] = None,
        engine: Optional[BaseInferenceEngine] = None,
        style_id: str = "",
        animation_ratio: float = 0.0,
        language: str = "en",
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
        batch_size: int = 25,
    ) -> List[VisualScene]:
        if not scenes:
            return scenes

        cast_registry = build_cast_registry(story_intelligence)
        if engine is None:
            return cls._apply_heuristic_direction(scenes, cast_registry, animation_ratio)

        cast_text = "\n".join(
            f"- {c['name']} ({c['role']}) -> rig: {c['stickadox_preset']} | {c['visual_lock']}"
            for c in cast_registry
        ) or "- Use scholar_historian for narrator and protagonist_orange / soldier_olive / woman_yellow for figures."

        logline = ""
        if story_intelligence and getattr(story_intelligence, "story_bible", None):
            logline = str(story_intelligence.story_bible.get("logline", "") or "")

        index_of = {s.scene_id: i for i, s in enumerate(scenes)}
        directed_map: Dict[str, Dict[str, Any]] = {}
        total = len(scenes)
        step = max(5, min(int(batch_size), 25))

        for start_i in range(0, total, step):
            if cancel_check and cancel_check():
                break
            batch = scenes[start_i : start_i + step]
            try:
                batch_res = cls._direct_batch(
                    batch=batch,
                    all_scenes=scenes,
                    index_of=index_of,
                    cast_text=cast_text,
                    logline=logline,
                    style_id=style_id,
                    animation_ratio=animation_ratio,
                    language=language,
                    engine=engine,
                )
                directed_map.update(batch_res)
            except Exception as exc:
                print(f"[DocumentaryDirector] Batch {batch[0].scene_id}-{batch[-1].scene_id} failed: {exc}")

            if progress_callback:
                done = min(start_i + len(batch), total)
                progress_callback(done, total, f"Directing storyboard shots ({done}/{total})...")

        cls._bind_shots_to_scenes(scenes, directed_map, cast_registry, forbid_stickman=any(k in (style_id or "").lower() for k in ("century_old", "history", "archival", "documentary")))
        return scenes

    @classmethod
    def _direct_batch(
        cls,
        batch: List[VisualScene],
        all_scenes: List[VisualScene],
        index_of: Dict[str, int],
        cast_text: str,
        logline: str,
        style_id: str,
        animation_ratio: float,
        language: str,
        engine: BaseInferenceEngine,
    ) -> Dict[str, Dict[str, Any]]:
        first_idx = index_of[batch[0].scene_id]
        last_idx = index_of[batch[-1].scene_id]
        before_ctx = "\n".join(
            f"- #{s.scene_id}: {s.narration_excerpt}"
            for s in all_scenes[max(0, first_idx - 3) : first_idx]
        ) or "(Opening of video)"
        after_ctx = "\n".join(
            f"- #{s.scene_id}: {s.narration_excerpt}"
            for s in all_scenes[last_idx + 1 : min(len(all_scenes), last_idx + 4)]
        ) or "(End of section)"

        target_lines = "\n".join(
            f"- scene_id={s.scene_id} ({s.duration:.2f}s) | spoken: \"{s.narration_excerpt}\" | seed: {s.visual_subject}"
            for s in batch
        )

        is_history_archival = any(k in (style_id or "").lower() for k in ("century_old", "history", "archival", "documentary"))
        mix_hint = (
            f"Target roughly {int(round(animation_ratio * 100))}% animated shots (tactical_map + parchment_card) "
            f"and {int(round((1.0 - animation_ratio) * 100))}% photographic shots (cinematic_scene + framed_archival)."
            if is_history_archival and animation_ratio >= 0.25
            else (
                f"Target roughly {int(round(animation_ratio * 100))}% animated shots (stickadox_stage + tactical_map + parchment_card) "
                f"and {int(round((1.0 - animation_ratio) * 100))}% photographic shots (cinematic_scene + framed_archival), "
                "prioritizing tactical_map over stickadox_stage whenever geography/scale/campaigns appear."
                if animation_ratio >= 0.25
                else "Prioritize cinematic_scene and framed_archival, using tactical_map where the narration directly calls for it."
            )
        )
        stick_rule = (
            "3. NEVER use 'stickadox_stage' in history/archival style — use 'cinematic_scene' or 'framed_archival' instead.\n"
            if is_history_archival
            else "3. 'stickadox_stage': Real Stickadox character stage acting out human dynamics, betrayal, alliances, succession, or comparisons with concrete props and 1-3 word callout labels (NEVER generic silhouettes).\n"
        )
        lang_hint = (
            ""
            if str(language or "en").lower().startswith("en")
            else f"Write labels and frame_caption in '{language}', while keeping composition in English."
        )

        system_prompt = (
            "You are an Academy-Award Documentary Director & Storyboard Supervisor.\n"
            "Before any image prompt, map, or Stickadox animation is generated, design the exact shot for each narration beat.\n"
            "Every visual MUST directly illustrate what the narrator is saying in that exact line.\n\n"
            "SHOT TYPES (choose the single best fit for each spoken line):\n"
            "1. 'cinematic_scene': Full-screen historical photograph (action, landscape, weather, battle, intimate character moment).\n"
            "2. 'framed_archival': A specific historical portrait, person introduction, or archival artifact hung inside a light gallery frame with the scholar_historian narrator presenting it (great for 'See this kid...', introducing key figures, or pivotal artifacts).\n"
            f"{stick_rule}"
            "4. 'tactical_map': Clean Imperial Atlas map ONLY when the line mentions geography, borders, empire scale, conquests, routes, or comparisons of territory (e.g. 'more land than Alexander the Great').\n"
            "5. 'parchment_card': Crisp archival ledger/card ONLY for explicit lists, years, numbers, or quoted rules.\n\n"
            f"VISUAL STYLE: {style_id or 'century_old_photograph'}\n"
            f"STORY LOGLINE: {logline}\n"
            f"CAST REGISTRY:\n{cast_text}\n\n"
            f"MIX GUIDANCE: {mix_hint}\n"
            f"{lang_hint}\n\n"
            "Return ONLY a valid JSON array where each element has:\n"
            "{\n"
            '  "scene_id": "001",\n'
            '  "shot_type": "cinematic_scene | framed_archival | stickadox_stage | tactical_map | parchment_card",\n'
            '  "visual_match_reason": "1 sentence explaining how this matches the spoken line",\n'
            '  "composition": "Concrete camera framing, background, action, and subject",\n'
            '  "environment": "Specific historical setting",\n'
            '  "actors": [{"name": "...", "preset": "from Cast Registry", "pose": "idle|walk|run|point|wave|sit|panic", "expression": "neutral|happy|shocked|terrified|sad|angry", "position": "left|center|right", "role": "..."}],\n'
            '  "props": ["optional concrete prop"],\n'
            '  "labels": ["1-3 word callout strictly from spoken line"],\n'
            '  "map_focus": {"countries": ["Country1"], "route_from": "", "route_to": "", "banner_title": "SHORT TITLE", "labels": ["REGION"]},\n'
            '  "frame_caption": "2-4 WORD TITLE (for framed_archival)",\n'
            '  "frame_subtitle": "short sub-caption (for framed_archival)",\n'
            '  "frame_layout": "single | single_with_bullets | dual_comparison",\n'
            '  "bullets": ["optional 2-3 short trait callouts for single_with_bullets"],\n'
            '  "lighting_mood": "bright_gallery | warm_interior | dark_candlelight (default bright_gallery; dark_candlelight ONLY for death/secret/tragedy)",\n'
            '  "narrator_cue": {"show": true, "side": "left"}\n'
            "}"
        )

        user_prompt = (
            f"CONTEXT BEFORE:\n{before_ctx}\n\n"
            f"DIRECT THESE {len(batch)} SCENES IN ORDER:\n{target_lines}\n\n"
            f"CONTEXT AFTER:\n{after_ctx}"
        )

        raw = engine.generate_text(
            prompt=user_prompt,
            system_prompt=system_prompt,
            temperature=0.25,
            max_tokens=min(20000, max(2500, len(batch) * 320)),
        )
        items = cls._parse_json_array(raw)
        out: Dict[str, Dict[str, Any]] = {}
        for it in items:
            if isinstance(it, dict) and it.get("scene_id"):
                sid = str(it["scene_id"]).strip().zfill(3)
                out[sid] = it
        return out

    @staticmethod
    def _parse_json_array(raw: str) -> List[Dict[str, Any]]:
        txt = (raw or "").strip()
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE | re.DOTALL).strip()
        try:
            parsed = json.loads(txt)
            if isinstance(parsed, list):
                return parsed
            if isinstance(parsed, dict):
                for k in ("shots", "scenes", "items", "storyboard"):
                    if isinstance(parsed.get(k), list):
                        return parsed[k]
        except Exception:
            pass
        m = re.search(r"\[.*\]", txt, re.DOTALL)
        if m:
            try:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, list):
                    return parsed
            except Exception:
                pass
        return []

    @classmethod
    def _bind_shots_to_scenes(
        cls,
        scenes: List[VisualScene],
        directed_map: Dict[str, Dict[str, Any]],
        cast_registry: List[Dict[str, str]],
        forbid_stickman: bool = False,
    ) -> None:
        preset_by_name = {c["name"].lower(): c["stickadox_preset"] for c in cast_registry}
        for sc in scenes:
            raw = directed_map.get(sc.scene_id) or directed_map.get(str(sc.scene_id).zfill(3))
            if not raw:
                continue

            st = str(raw.get("shot_type") or "cinematic_scene").strip().lower()
            if st not in VALID_SHOT_TYPES:
                st = "cinematic_scene"
            if forbid_stickman and st == "stickadox_stage":
                st = "cinematic_scene"

            actors: List[DirectorActor] = []
            for a in (raw.get("actors") or [])[:4]:
                if not isinstance(a, dict):
                    continue
                aname = str(a.get("name") or "").strip()
                apreset = str(a.get("preset") or preset_by_name.get(aname.lower(), "protagonist_orange")).strip()
                if apreset not in VALID_PRESETS:
                    apreset = preset_by_name.get(aname.lower(), "protagonist_orange")
                apose = str(a.get("pose") or "idle").strip().lower()
                if apose not in VALID_POSES:
                    apose = "idle"
                aexpr = str(a.get("expression") or "neutral").strip().lower()
                if aexpr not in VALID_EXPRESSIONS:
                    aexpr = "neutral"
                apos = str(a.get("position") or "center").strip().lower()
                if apos not in ("left", "center", "right"):
                    apos = "center"
                actors.append(DirectorActor(
                    name=aname,
                    preset=apreset,
                    pose=apose,
                    expression=aexpr,
                    position=apos,
                    role=str(a.get("role") or ""),
                ))

            cue = raw.get("narrator_cue") if isinstance(raw.get("narrator_cue"), dict) else {}
            default_show = st in ("framed_archival", "stickadox_stage", "tactical_map", "parchment_card")
            shot = DirectorShot(
                shot_type=st,
                visual_match_reason=str(raw.get("visual_match_reason") or "").strip(),
                composition=str(raw.get("composition") or "").strip(),
                environment=str(raw.get("environment") or "").strip(),
                actors=actors,
                props=[str(p).strip() for p in (raw.get("props") or []) if str(p).strip()][:5],
                labels=[str(l).strip() for l in (raw.get("labels") or []) if str(l).strip()][:4],
                map_focus=raw.get("map_focus") if isinstance(raw.get("map_focus"), dict) else {},
                frame_caption=str(raw.get("frame_caption") or "").strip(),
                frame_subtitle=str(raw.get("frame_subtitle") or "").strip(),
                frame_layout=(str(raw.get("frame_layout") or "single").strip().lower() if str(raw.get("frame_layout") or "").strip().lower() in ("single", "single_with_bullets", "dual_comparison") else "single"),
                bullets=[str(b).strip() for b in (raw.get("bullets") or []) if str(b).strip()][:3],
                lighting_mood=(str(raw.get("lighting_mood") or "bright_gallery").strip().lower() if str(raw.get("lighting_mood") or "").strip().lower() in ("bright_gallery", "warm_interior", "dark_candlelight") else "bright_gallery"),
                narrator_cue={
                    "show": bool(cue.get("show", default_show)),
                    "side": "right" if str(cue.get("side", "left")).lower() == "right" else "left",
                },
            )
            sc.director_shot = shot

            if shot.composition:
                sc.visual_description = shot.composition
            if shot.environment:
                sc.environment = shot.environment
                sc.location_id = shot.environment
            if shot.visual_match_reason:
                sc.visual_purpose = shot.visual_match_reason

            if st == "framed_archival":
                sc.visual_modality = "framed_archival"
            elif st == "stickadox_stage":
                sc.visual_modality = "stickadox_scene"
            elif st == "tactical_map":
                sc.visual_modality = "tactical_map"
            elif st == "parchment_card":
                txt = (sc.narration_excerpt or "").lower()
                sc.visual_modality = (
                    "data_counter"
                    if re.search(r"(\$|%|\bmillion\b|\bthousand\b|\bbillion\b|\bpercent\b|\b\d{2,}\b)", txt)
                    else "historical_document"
                )
            else:
                sc.visual_modality = "cinematic_scene"

    @classmethod
    def _apply_heuristic_direction(
        cls,
        scenes: List[VisualScene],
        cast_registry: List[Dict[str, str]],
        animation_ratio: float,
    ) -> List[VisualScene]:
        """Deterministic offline fallback when no LLM engine is provided."""
        for sc in scenes:
            if sc.director_shot is not None:
                continue
            mod = getattr(sc, "visual_modality", "cinematic_scene")
            if mod == "tactical_map":
                st = "tactical_map"
            elif mod == "stickadox_scene":
                st = "stickadox_stage"
            elif mod in ("historical_document", "data_counter", "infographic_chart"):
                st = "parchment_card"
            elif mod == "framed_archival":
                st = "framed_archival"
            else:
                st = "cinematic_scene"

            sc.director_shot = DirectorShot(
                shot_type=st,
                visual_match_reason=sc.visual_purpose or "Aligned with narration beat.",
                composition=sc.visual_description or sc.visual_subject,
                environment=sc.environment or "",
                narrator_cue={"show": st != "cinematic_scene", "side": "left"},
            )
        return scenes

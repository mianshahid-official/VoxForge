"""
3-Pass Visual Director Stage (between Stage 1 Bibles and Stage 2 Storyboard).

Single source of truth for scene cuts, modality choices, framing, camera motion,
transitions, overlay intent, continuity state, unique setup IDs, and opening hook.
Outputs `director_plan.json` per project.

Rules:
- Director system prompt is loaded from `config/system_prompts/visual_director.txt`
  (fails loudly if missing; zero silent fallback).
- Quotas are loaded from `config/director_quotas.json`.
- Pass 3 validation is deterministic and fails loudly via `DirectorValidationError`
  after up to 3 LLM repair rounds. Never silently relabels or forces scenes.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.models.director_plan import (
    ALL_DIRECTOR_MODALITIES,
    ANIMATED_MODALITIES,
    ContinuityState,
    DirectorPlan,
    DirectorVisual,
    HookDesign,
)
from app.models.planning import StoryIntelligence
from app.models.scene import VisualScene
from app.models.timeline import NarrationData
from backend.inference.engine import BaseInferenceEngine

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PROMPT_FILE = REPO_ROOT / "config" / "system_prompts" / "visual_director.txt"
QUOTAS_FILE = REPO_ROOT / "config" / "director_quotas.json"


class DirectorValidationError(RuntimeError):
    """Raised loudly when a DirectorPlan fails deterministic validation after max repair rounds."""

    def __init__(self, message: str, violations: List[str], plan: Optional[DirectorPlan] = None):
        super().__init__(message)
        self.violations = list(violations)
        self.plan = plan


def load_director_prompt() -> str:
    """Loads the Visual Director system prompt. Fails loudly if missing or empty."""
    if not PROMPT_FILE.is_file():
        raise FileNotFoundError(
            f"Visual Director system prompt missing at '{PROMPT_FILE}'. "
            "Refusing to run with a silent fallback."
        )
    text = PROMPT_FILE.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"Visual Director system prompt at '{PROMPT_FILE}' is empty.")
    return text


def load_director_quotas(style_id: str) -> Dict[str, Any]:
    """Loads per-style director quotas from config/director_quotas.json. Fails loudly if missing."""
    if not QUOTAS_FILE.is_file():
        raise FileNotFoundError(
            f"Director quotas config missing at '{QUOTAS_FILE}'."
        )
    data = json.loads(QUOTAS_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "default" not in data:
        raise ValueError(f"Invalid director quotas config at '{QUOTAS_FILE}'.")
    key = (style_id or "").strip().lower()
    if key in data:
        cfg = dict(data["default"])
        cfg.update(data[key])
        return cfg
    if "century_old" in key and "century_old_photograph" in data:
        cfg = dict(data["default"])
        cfg.update(data["century_old_photograph"])
        return cfg
    if "stick" in key and "stickman_explainer" in data:
        cfg = dict(data["default"])
        cfg.update(data["stickman_explainer"])
        return cfg
    return dict(data["default"])


def _extract_json_payload(raw: str) -> Any:
    txt = (raw or "").strip()
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        return json.loads(txt)
    except Exception:
        pass
    for pattern in (r"\{.*\}", r"\[.*\]"):
        m = re.search(pattern, txt, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                continue
    raise ValueError(f"Director LLM returned non-JSON output: {txt[:240]}")


def _full_bible_json(story_intelligence: Optional[StoryIntelligence]) -> str:
    """Serializes the FULL Stage 1 bibles (never a truncated summary)."""
    if story_intelligence is None:
        return "{}"
    if hasattr(story_intelligence, "model_dump"):
        payload = story_intelligence.model_dump()
    elif isinstance(story_intelligence, dict):
        payload = story_intelligence
    else:
        payload = {"summary": str(story_intelligence)}
    return json.dumps(payload, indent=2, ensure_ascii=False)


def _words_from_narration(narration: Optional[NarrationData], script_text: str) -> List[Dict[str, Any]]:
    words: List[Dict[str, Any]] = []
    if narration and getattr(narration, "words", None):
        for idx, w in enumerate(narration.words):
            w_txt = str(getattr(w, "word", "") if not isinstance(w, dict) else w.get("word", "")).strip()
            w_st = float(getattr(w, "start", 0.0) if not isinstance(w, dict) else w.get("start", 0.0))
            w_en = float(getattr(w, "end", w_st + 0.2) if not isinstance(w, dict) else w.get("end", w_st + 0.2))
            if w_en < w_st:
                w_en = w_st
            words.append({"idx": idx, "word": w_txt, "start": round(w_st, 3), "end": round(w_en, 3)})
    if not words and script_text:
        tokens = script_text.split()
        t = 0.0
        for idx, tok in enumerate(tokens):
            d = 0.36
            words.append({"idx": idx, "word": tok, "start": round(t, 3), "end": round(t + d, 3)})
            t += d
    return words


def validate_director_plan(
    plan: DirectorPlan,
    words: List[Dict[str, Any]],
    quotas: Dict[str, Any],
    enforce_exact_quota: bool = True,
) -> List[str]:
    """
    Deterministic Pass 3 validator. Returns list of human-readable violation strings
    (empty list == valid plan). Never mutates or silently fixes the plan.
    """
    violations: List[str] = []
    n_words = len(words)
    min_d = float(quotas.get("min_duration", 1.0)) - 0.05
    max_d = float(quotas.get("max_duration", 5.0)) + 0.05
    allowed_mods = set(quotas.get("allowed_modalities") or ALL_DIRECTOR_MODALITIES)
    static_stills = quotas.get("still_camera_motion") == "static"

    if not plan.visuals:
        return ["Plan contains zero visuals."]

    # 1. Word coverage (every word 0..n_words-1 assigned exactly once, contiguous)
    covered: Dict[int, List[str]] = {}
    prev_end_idx = -1
    prev_end_time: Optional[float] = None
    seen_setups: Dict[str, str] = {}
    prev_combo: Optional[Tuple[str, str]] = None

    for v in plan.visuals:
        if v.start_word_idx > v.end_word_idx:
            violations.append(f"Visual {v.visual_id}: start_word_idx ({v.start_word_idx}) > end_word_idx ({v.end_word_idx}).")
        if v.start_word_idx != prev_end_idx + 1:
            violations.append(
                f"Visual {v.visual_id}: word span gap/overlap (expected start_word_idx={prev_end_idx + 1}, got {v.start_word_idx})."
            )
        prev_end_idx = v.end_word_idx
        for wi in range(v.start_word_idx, v.end_word_idx + 1):
            covered.setdefault(wi, []).append(v.visual_id)

        # 2. Timing gaps/overlaps
        if prev_end_time is not None:
            gap = round(v.start_time - prev_end_time, 3)
            if gap > 0.25:
                violations.append(f"Visual {v.visual_id}: timeline gap of {gap:.2f}s before start ({v.start_time:.2f}s).")
            elif gap < -0.15:
                violations.append(f"Visual {v.visual_id}: timeline overlap of {abs(gap):.2f}s at start ({v.start_time:.2f}s).")
        prev_end_time = v.end_time

        # 3. Duration bounds (1-5s)
        if v.duration < min_d:
            violations.append(f"Visual {v.visual_id}: duration {v.duration:.2f}s below minimum {quotas.get('min_duration', 1.0):.1f}s.")
        if v.duration > max_d:
            violations.append(f"Visual {v.visual_id}: duration {v.duration:.2f}s exceeds maximum {quotas.get('max_duration', 5.0):.1f}s.")

        # 4. Modality allowed
        if v.modality not in allowed_mods:
            violations.append(
                f"Visual {v.visual_id}: modality '{v.modality}' not in allowed modalities {sorted(allowed_mods)}."
            )

        # 5. Century-old static stills rule
        if static_stills and v.modality == "cinematic_scene" and v.camera_motion != "static":
            violations.append(
                f"Visual {v.visual_id}: still style requires camera_motion='static', got '{v.camera_motion}'."
            )

        # 6. Adjacent variety (no two adjacent share modality + framing)
        combo = (v.modality, (v.framing or "").strip().lower())
        if prev_combo is not None and combo == prev_combo:
            violations.append(
                f"Visual {v.visual_id}: repeats adjacent (modality='{combo[0]}', framing='{combo[1]}')."
            )
        prev_combo = combo

        # 7. Unique setup_id (zero repeated visuals ever)
        sid = (v.setup_id or "").strip()
        if not sid:
            violations.append(f"Visual {v.visual_id}: missing unique setup_id.")
        elif sid in seen_setups:
            violations.append(f"Visual {v.visual_id}: duplicate setup_id '{sid}' already used by visual {seen_setups[sid]}.")
        else:
            seen_setups[sid] = v.visual_id

    if n_words > 0:
        missing_words = [i for i in range(n_words) if i not in covered]
        dup_words = [i for i, vids in covered.items() if len(vids) > 1]
        if missing_words:
            violations.append(f"Uncovered narration words ({len(missing_words)}): first missing idx={missing_words[0]}.")
        if dup_words:
            violations.append(f"Duplicate-assigned narration words ({len(dup_words)}): first dup idx={dup_words[0]}.")
        if plan.visuals[-1].end_word_idx != n_words - 1:
            violations.append(
                f"Final visual ends at word_idx {plan.visuals[-1].end_word_idx}, expected {n_words - 1}."
            )

    # 8. Hook present in first 3 seconds
    hook_ok = False
    if plan.hook_design and plan.hook_design.visual_id:
        hv = next((x for x in plan.visuals if x.visual_id == plan.hook_design.visual_id), None)
        if hv is not None and hv.start_time <= 3.0:
            hook_ok = True
    if not hook_ok:
        violations.append("Opening hook missing or starts after 3.0s.")

    # 9. Exact animation quota
    if enforce_exact_quota:
        actual_anim = sum(1 for v in plan.visuals if v.modality in ANIMATED_MODALITIES)
        if actual_anim != plan.target_animated_count:
            violations.append(
                f"Animation quota mismatch: expected {plan.target_animated_count} animated visuals "
                f"(ratio={plan.animation_ratio:.2f} of {len(plan.visuals)}), got {actual_anim}."
            )

    return violations


class VisualDirector:
    """3-pass documentary Visual Director producing validated `director_plan.json`."""

    @classmethod
    def create_plan(
        cls,
        script_text: str,
        narration: Optional[NarrationData],
        story_intelligence: Optional[StoryIntelligence],
        style_id: str,
        engine: BaseInferenceEngine,
        animation_ratio: Optional[float] = None,
        language: str = "en",
        project_dir: Optional[Path] = None,
        chunk_word_limit: int = 240,
        max_repair_rounds: int = 3,
        progress_callback: Optional[Callable[[float, str], None]] = None,
    ) -> DirectorPlan:
        system_prompt = load_director_prompt()
        quotas = load_director_quotas(style_id)
        ratio = float(
            quotas["default_animation_ratio"]
            if animation_ratio is None
            else animation_ratio
        )
        ratio = max(0.0, min(1.0, ratio))

        words = _words_from_narration(narration, script_text)
        if not words:
            raise ValueError("Cannot run VisualDirector on empty narration/script.")

        bible_json = _full_bible_json(story_intelligence)

        # ---- PASS 1: Beat Segmentation (chunked with continuity carried forward) ----
        raw_beats: List[Dict[str, Any]] = []
        continuity = {"who": [], "where": "", "when": ""}
        total_words = len(words)
        cursor = 0
        chunk_idx = 0
        while cursor < total_words:
            chunk_idx += 1
            chunk_end = min(total_words, cursor + chunk_word_limit)
            chunk_words = words[cursor:chunk_end]
            if progress_callback:
                progress_callback(10.0 + (cursor / total_words) * 30.0, f"[DIRECTOR] Pass 1: Segmenting idea beats (chunk {chunk_idx})...")
            beats = cls._pass1_segment_chunk(
                system_prompt=system_prompt,
                chunk_words=chunk_words,
                bible_json=bible_json,
                continuity=continuity,
                style_id=style_id,
                language=language,
                engine=engine,
            )
            raw_beats.extend(beats)
            if beats and isinstance(beats[-1].get("continuity_state"), dict):
                continuity = beats[-1]["continuity_state"]
            cursor = chunk_end

        # ---- PASS 2: Modality + Presentation Assignment under exact style quotas ----
        if progress_callback:
            progress_callback(45.0, f"[DIRECTOR] Pass 2: Assigning modalities & presentation for {len(raw_beats)} beats...")
        visuals, hook_design = cls._pass2_assign_presentation(
            system_prompt=system_prompt,
            beats=raw_beats,
            words=words,
            bible_json=bible_json,
            style_id=style_id,
            quotas=quotas,
            ratio=ratio,
            language=language,
            engine=engine,
        )

        plan = cls._build_plan_object(visuals, hook_design, words, style_id, ratio, language)

        # ---- PASS 3: Deterministic validation + up to 3 LLM repair rounds (fail loud) ----
        violations = validate_director_plan(plan, words, quotas, enforce_exact_quota=True)
        repair_round = 0
        while violations and repair_round < max_repair_rounds:
            repair_round += 1
            if progress_callback:
                progress_callback(70.0 + repair_round * 8.0, f"[DIRECTOR] Pass 3: Repair round {repair_round}/{max_repair_rounds} ({len(violations)} violation(s))...")
            plan = cls._pass3_repair(
                system_prompt=system_prompt,
                plan=plan,
                violations=violations,
                words=words,
                quotas=quotas,
                ratio=ratio,
                style_id=style_id,
                language=language,
                engine=engine,
            )
            violations = validate_director_plan(plan, words, quotas, enforce_exact_quota=True)

        plan.repair_rounds_used = repair_round
        plan.validation_errors = violations
        plan.validation_passed = len(violations) == 0

        if project_dir is not None:
            out_path = Path(project_dir) / "director_plan.json"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

        if violations:
            bullet_list = "\n".join(f"  - {err}" for err in violations[:30])
            raise DirectorValidationError(
                f"DirectorPlan failed validation after {repair_round} repair round(s) "
                f"({len(violations)} violation(s)):\n{bullet_list}",
                violations=violations,
                plan=plan,
            )

        if progress_callback:
            progress_callback(100.0, f"[DIRECTOR] Plan validated: {plan.total_visuals} unique visuals.")
        return plan

    @classmethod
    def _pass1_segment_chunk(
        cls,
        system_prompt: str,
        chunk_words: List[Dict[str, Any]],
        bible_json: str,
        continuity: Dict[str, Any],
        style_id: str,
        language: str,
        engine: BaseInferenceEngine,
    ) -> List[Dict[str, Any]]:
        w_start = chunk_words[0]["idx"]
        w_end = chunk_words[-1]["idx"]
        word_stream = " ".join(f"[{w['idx']}:{w['word']}@{w['start']:.2f}-{w['end']:.2f}]" for w in chunk_words)
        user_prompt = (
            "PASS 1 — IDEA-BEAT SEGMENTATION.\n"
            f"Style: {style_id} | Language: {language}\n"
            f"Required contiguous word range: start_word_idx={w_start} through end_word_idx={w_end} (every word exactly once).\n"
            f"Prior continuity state: {json.dumps(continuity, ensure_ascii=False)}\n"
            f"FULL STAGE 1 BIBLES:\n{bible_json}\n\n"
            f"WORD STREAM:\n{word_stream}\n\n"
            "Return JSON: {\"beats\": [{\"start_word_idx\": int, \"end_word_idx\": int, "
            "\"content_brief\": str, \"continuity_state\": {\"who\": [str], \"where\": str, \"when\": str}}]}\n"
            "Every beat MUST last strictly between 1.0s and 5.0s."
        )
        raw = engine.generate_text(prompt=user_prompt, system_prompt=system_prompt, temperature=0.2, max_tokens=16000)
        parsed = _extract_json_payload(raw)
        if isinstance(parsed, dict) and isinstance(parsed.get("beats"), list):
            return parsed["beats"]
        if isinstance(parsed, list):
            return parsed
        raise ValueError("Pass 1 did not return a 'beats' array.")

    @classmethod
    def _pass2_assign_presentation(
        cls,
        system_prompt: str,
        beats: List[Dict[str, Any]],
        words: List[Dict[str, Any]],
        bible_json: str,
        style_id: str,
        quotas: Dict[str, Any],
        ratio: float,
        language: str,
        engine: BaseInferenceEngine,
    ) -> Tuple[List[DirectorVisual], HookDesign]:
        total_v = len(beats)
        target_anim = int(round(total_v * ratio))
        target_still = total_v - target_anim
        allowed = quotas.get("allowed_modalities", list(ALL_DIRECTOR_MODALITIES))
        static_motion = quotas.get("still_camera_motion", "static")
        ovl_pct = float(quotas.get("overlay_percentage", 0.12))

        beats_summary = []
        for i, b in enumerate(beats):
            s_idx = int(b["start_word_idx"])
            e_idx = int(b["end_word_idx"])
            st_t = words[s_idx]["start"] if 0 <= s_idx < len(words) else 0.0
            en_t = words[e_idx]["end"] if 0 <= e_idx < len(words) else st_t
            txt = " ".join(w["word"] for w in words[s_idx : e_idx + 1])
            beats_summary.append({
                "visual_id": f"{i + 1:03d}",
                "start_word_idx": s_idx,
                "end_word_idx": e_idx,
                "start_time": st_t,
                "end_time": en_t,
                "duration": round(max(0.01, en_t - st_t), 3),
                "narration_text": txt,
                "content_brief": b.get("content_brief", ""),
                "continuity_state": b.get("continuity_state", {}),
            })

        user_prompt = (
            "PASS 2 — MODALITY & PRESENTATION ASSIGNMENT.\n"
            f"Style: {style_id} | Language: {language} | Pacing: {quotas.get('pacing', 'balanced')}\n"
            f"ALLOWED_MODALITIES: {json.dumps(allowed)}\n"
            f"EXACT QUOTA: total_visuals={total_v}, EXACT animated_count={target_anim} "
            f"(any of {[m for m in allowed if m in ANIMATED_MODALITIES]}), EXACT cinematic_scene count={target_still}.\n"
            f"Overlay target: ~{int(round(total_v * ovl_pct))} visuals.\n"
            f"Still-image camera_motion rule: '{static_motion}' (for cinematic_scene).\n"
            f"Rhythm rule: NEVER give two adjacent visuals the same (modality, framing).\n"
            f"Uniqueness rule: EVERY visual must have a globally unique setup_id.\n"
            f"Opening hook rule: designate a hook covering start_time <= 3.0s.\n\n"
            f"FULL STAGE 1 BIBLES:\n{bible_json}\n\n"
            f"BEATS:\n{json.dumps(beats_summary, ensure_ascii=False)}\n\n"
            "Return JSON: {\"hook_design\": {\"visual_id\": \"001\", \"strategy\": str, \"rationale\": str}, "
            "\"visuals\": [{visual_id, start_word_idx, end_word_idx, start_time, end_time, duration, "
            "modality, modality_rationale, framing, camera_motion, transition_in, transition_out, "
            "overlay_intent, content_brief, continuity_state, setup_id, is_hook}]}"
        )
        raw = engine.generate_text(prompt=user_prompt, system_prompt=system_prompt, temperature=0.25, max_tokens=20000)
        parsed = _extract_json_payload(raw)
        if not isinstance(parsed, dict) or not isinstance(parsed.get("visuals"), list):
            raise ValueError("Pass 2 did not return a 'visuals' array.")

        hk_raw = parsed.get("hook_design") or {}
        hook_design = HookDesign(
            visual_id=str(hk_raw.get("visual_id") or "001").zfill(3),
            strategy=str(hk_raw.get("strategy") or ""),
            rationale=str(hk_raw.get("rationale") or ""),
        )
        visuals = cls._hydrate_visuals(parsed["visuals"], words, hook_design.visual_id)
        return visuals, hook_design

    @classmethod
    def _pass3_repair(
        cls,
        system_prompt: str,
        plan: DirectorPlan,
        violations: List[str],
        words: List[Dict[str, Any]],
        quotas: Dict[str, Any],
        ratio: float,
        style_id: str,
        language: str,
        engine: BaseInferenceEngine,
    ) -> DirectorPlan:
        allowed = quotas.get("allowed_modalities", [])
        anim_mods = [m for m in allowed if m in ANIMATED_MODALITIES]
        actual_anim = sum(1 for v in plan.visuals if v.modality in ANIMATED_MODALITIES)
        actual_still = sum(1 for v in plan.visuals if v.modality == "cinematic_scene")
        user_prompt = (
            "PASS 3 — REPAIR DIRECTOR PLAN.\n"
            "Fix EVERY validation violation listed below while preserving narrative quality.\n"
            f"Style: {style_id} | ALLOWED_MODALITIES: {json.dumps(allowed)} | "
            f"Still camera_motion: '{quotas.get('still_camera_motion', 'static')}'.\n"
            f"Animated modalities are STRICTLY: {json.dumps(anim_mods)}. Still modality is STRICTLY: ['cinematic_scene'].\n"
            f"Current counts: {actual_anim} animated, {actual_still} cinematic_scene (total {len(plan.visuals)}).\n"
            f"REQUIRED EXACT counts: {plan.target_animated_count} animated, {plan.target_still_count} cinematic_scene (ratio={ratio:.2f}).\n"
            f"Total words: {len(words)} (indices 0..{len(words) - 1}).\n\n"
            "VIOLATIONS TO FIX:\n" + "\n".join(f"- {v}" for v in violations) + "\n\n"
            f"CURRENT PLAN:\n{plan.model_dump_json()}\n\n"
            "Return the complete repaired JSON object with 'hook_design' and 'visuals'."
        )
        raw = engine.generate_text(prompt=user_prompt, system_prompt=system_prompt, temperature=0.15, max_tokens=20000)
        parsed = _extract_json_payload(raw)
        if not isinstance(parsed, dict) or not isinstance(parsed.get("visuals"), list):
            raise ValueError("Pass 3 repair did not return a 'visuals' array.")
        hk_raw = parsed.get("hook_design") or {}
        hook_design = HookDesign(
            visual_id=str(hk_raw.get("visual_id") or (plan.hook_design.visual_id if plan.hook_design else "001")).zfill(3),
            strategy=str(hk_raw.get("strategy") or ""),
            rationale=str(hk_raw.get("rationale") or ""),
        )
        repaired_visuals = cls._hydrate_visuals(parsed["visuals"], words, hook_design.visual_id)
        return cls._build_plan_object(repaired_visuals, hook_design, words, style_id, ratio, language)

    @staticmethod
    def _hydrate_visuals(raw_list: List[Dict[str, Any]], words: List[Dict[str, Any]], hook_vid: str) -> List[DirectorVisual]:
        out: List[DirectorVisual] = []
        for idx, item in enumerate(raw_list):
            vid = str(item.get("visual_id") or f"{idx + 1:03d}").zfill(3)
            s_idx = int(item.get("start_word_idx", 0))
            e_idx = int(item.get("end_word_idx", s_idx))
            st_t = float(item["start_time"]) if item.get("start_time") is not None else (
                words[s_idx]["start"] if 0 <= s_idx < len(words) else 0.0
            )
            en_t = float(item["end_time"]) if item.get("end_time") is not None else (
                words[e_idx]["end"] if 0 <= e_idx < len(words) else st_t
            )
            dur = round(float(item["duration"]) if item.get("duration") is not None else max(0.0, en_t - st_t), 3)
            narr_txt = " ".join(w["word"] for w in words[max(0, s_idx) : min(len(words), e_idx + 1)])
            cs_raw = item.get("continuity_state") if isinstance(item.get("continuity_state"), dict) else {}
            out.append(DirectorVisual(
                visual_id=vid,
                start_word_idx=s_idx,
                end_word_idx=e_idx,
                start_time=round(st_t, 3),
                end_time=round(en_t, 3),
                duration=dur,
                narration_text=narr_txt,
                modality=str(item.get("modality") or "cinematic_scene").strip(),
                modality_rationale=str(item.get("modality_rationale") or "").strip(),
                framing=str(item.get("framing") or "medium").strip().lower(),
                camera_motion=str(item.get("camera_motion") or "static").strip().lower(),
                transition_in=str(item.get("transition_in") or "cut").strip().lower(),
                transition_out=str(item.get("transition_out") or "cut").strip().lower(),
                overlay_intent=str(item.get("overlay_intent") or "").strip(),
                content_brief=str(item.get("content_brief") or "").strip(),
                continuity_state=ContinuityState(
                    who=[str(x) for x in (cs_raw.get("who") or [])],
                    where=str(cs_raw.get("where") or ""),
                    when=str(cs_raw.get("when") or ""),
                ),
                setup_id=str(item.get("setup_id") or "").strip(),
                is_hook=(vid == hook_vid or bool(item.get("is_hook", False))),
            ))
        return out

    @staticmethod
    def _build_plan_object(
        visuals: List[DirectorVisual],
        hook_design: HookDesign,
        words: List[Dict[str, Any]],
        style_id: str,
        ratio: float,
        language: str,
    ) -> DirectorPlan:
        counts: Dict[str, int] = {}
        for v in visuals:
            counts[v.modality] = counts.get(v.modality, 0) + 1
        total_v = len(visuals)
        target_anim = int(round(total_v * ratio))
        return DirectorPlan(
            style_id=style_id,
            animation_ratio=ratio,
            language=language,
            total_visuals=total_v,
            total_words=len(words),
            total_duration=round(visuals[-1].end_time - visuals[0].start_time, 3) if visuals else 0.0,
            modality_counts=counts,
            target_animated_count=target_anim,
            target_still_count=total_v - target_anim,
            hook_design=hook_design,
            visuals=visuals,
        )

    @staticmethod
    def plan_to_scenes(plan: DirectorPlan) -> List[VisualScene]:
        """Converts a validated DirectorPlan into Stage 2 VisualScene objects 1-to-1."""
        scenes: List[VisualScene] = []
        for idx, v in enumerate(plan.visuals, start=1):
            toks = v.narration_text.split()
            scenes.append(VisualScene(
                scene_id=v.visual_id,
                index=idx,
                chronological_order=idx,
                start=v.start_time,
                end=v.end_time,
                duration=v.duration,
                start_word_index=v.start_word_idx,
                end_word_index=v.end_word_idx,
                start_word=toks[0] if toks else None,
                end_word=toks[-1] if toks else None,
                narration_excerpt=v.narration_text,
                visual_subject=v.content_brief[:120] or f"Visual {v.visual_id}",
                visual_description=v.content_brief,
                environment=v.continuity_state.where,
                character_ids=list(v.continuity_state.who),
                location_id=v.continuity_state.where or None,
                visual_modality=v.modality,
                modality_rationale=v.modality_rationale,
                visual_purpose=v.modality_rationale,
                framing_suggestion=v.framing,
                camera_motion=v.camera_motion,
                transition_in=v.transition_in,
                transition_out=v.transition_out,
                overlay_intent=v.overlay_intent,
                setup_id=v.setup_id,
                director_plan_visual_id=v.visual_id,
                is_hook=v.is_hook,
            ))
        return scenes

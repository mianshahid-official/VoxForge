"""
Stickadox Procedural Vector Animation Engine for Script Beanie.
Validates LLM-directed SceneSpecs with strict Pydantic enum fallbacks,
drives stickman lip-sync from speech.json word timestamps, and renders MP4 clips
via app/engines/render_stickadox_scene.mjs on a single persistent Playwright browser.
"""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.models.scene import VisualScene
from app.models.timeline import NarrationData

ENGINES_DIR = Path(__file__).resolve().parent.parent / "engines"
STICKADOX_RUNNER = ENGINES_DIR / "render_stickadox_scene.mjs"
STICKADOX_DIST = ENGINES_DIR / "stickadox" / "dist" / "render.html"
PLAYWRIGHT_MODULES = ENGINES_DIR / "mapcast" / "node_modules"

VALID_TEMPLATES = (
    "TitleHook", "EcuReaction", "SideStage", "WideEstablishing",
    "BlueprintHud", "PovInsert", "SplitDilemma", "OutroCard", "CaseFileDossier", "VerdictCards",
)
VALID_ENVIRONMENTS = (
    "space_stars", "mars_surface", "mars_cavern", "ocean_night", "underwater_rays",
    "city_night", "war_beach", "control_room", "blueprint_grid", "sunset_cemetery",
    "elevator", "classroom", "boardroom", "living_room_dark", "cafe_abandoned",
    "home_table", "office_desk",
)
VALID_PRESETS = (
    "protagonist_orange", "soldier_olive", "tommy_khaki", "engineer_blue",
    "scientist_bun", "tech_yellow_cap", "guard_white_cap", "woman_yellow",
    "alien_cyan", "office_coworker", "teacher_glasses", "student_casual",
    "executive_suit", "partner_purple", "scholar_historian",
)
VALID_POSES = ("idle", "walk", "run", "swim", "float_back", "crawl", "point", "wave", "sit", "panic")
VALID_EXPRESSIONS = ("neutral", "happy", "shocked", "terrified", "sad", "angry", "alien")
VALID_MOUTHS = ("closed", "smile", "frown", "o_gasp", "squiggle", "talk_cadence")
VALID_HUDS = (
    "StatBar", "DnaHelix", "TargetReticle",
    "CasualtyGrid", "SonarRadar", "WaveformSpike", "SecretLocks", "CognitiveOverload",
)
VALID_PARTICLES = ("none", "stars", "dust", "bubbles", "rain")
VALID_SFX = ("boom", "splash", "ring_ping", "alert", "tick", "heartbeat")


class StickadoxCallout(BaseModel):
    text: str = "KEY INSIGHT"
    color: str = "#FFBA6B"
    y: int = 240


class StickadoxCharacter(BaseModel):
    id: str = "char_1"
    preset: str = "protagonist_orange"
    x: float = 540.0
    y: float = 1280.0
    scale: float = 1.45
    facing: Literal["left", "right"] = "right"
    pose: str = "idle"
    expression: str = "neutral"
    mouthMode: str = "talk_cadence"
    rimColor: str = "#6CE5FF"
    rimSide: Literal["left", "right"] = "left"
    sweat: bool = False
    tears: bool = False

    @field_validator("preset", mode="before")
    @classmethod
    def _clamp_preset(cls, v):
        s = str(v or "").strip()
        return s if s in VALID_PRESETS else "protagonist_orange"

    @field_validator("pose", mode="before")
    @classmethod
    def _clamp_pose(cls, v):
        s = str(v or "").strip()
        return s if s in VALID_POSES else "idle"

    @field_validator("expression", mode="before")
    @classmethod
    def _clamp_expr(cls, v):
        s = str(v or "").strip()
        return s if s in VALID_EXPRESSIONS else "neutral"

    @field_validator("mouthMode", mode="before")
    @classmethod
    def _clamp_mouth(cls, v):
        s = str(v or "").strip()
        return s if s in VALID_MOUTHS else "talk_cadence"


class StickadoxSfxEvent(BaseModel):
    time: float = 0.25
    preset: str = "tick"

    @field_validator("preset", mode="before")
    @classmethod
    def _clamp_sfx(cls, v):
        s = str(v or "").strip()
        return s if s in VALID_SFX else "tick"


class StickadoxSceneSpec(BaseModel):
    """Strict validated schema for Stickadox animations (clamps invalid LLM enums)."""
    template: str = "BlueprintHud"
    environment: str = "blueprint_grid"
    particleMode: str = "dust"
    width: int = 1280
    height: int = 720
    fps: int = 24
    duration: float = 4.0
    archive_grade: bool = False
    timeBadge: Optional[str] = None
    calloutText: Optional[StickadoxCallout] = None
    characters: List[StickadoxCharacter] = Field(default_factory=list)
    hudConfig: Optional[Dict[str, Any]] = None
    povConfig: Optional[Dict[str, Any]] = None
    splitConfig: Optional[Dict[str, Any]] = None
    countdownValue: Optional[int] = None
    countdownTimeline: Optional[List[Dict[str, Any]]] = None
    tracks: List[Dict[str, Any]] = Field(default_factory=list)
    transparent: bool = False
    shakeAt: List[float] = Field(default_factory=list)
    ripplesAt: List[float] = Field(default_factory=list)
    sfxEvents: List[StickadoxSfxEvent] = Field(default_factory=list)
    wordTimings: List[Dict[str, Any]] = Field(default_factory=list)

    @field_validator("template", mode="before")
    @classmethod
    def _clamp_tpl(cls, v):
        s = str(v or "").strip()
        return s if s in VALID_TEMPLATES else "BlueprintHud"

    @field_validator("environment", mode="before")
    @classmethod
    def _clamp_env(cls, v):
        s = str(v or "").strip()
        return s if s in VALID_ENVIRONMENTS else "blueprint_grid"

    @field_validator("particleMode", mode="before")
    @classmethod
    def _clamp_part(cls, v):
        s = str(v or "").strip()
        return s if s in VALID_PARTICLES else "dust"

    @field_validator("timeBadge", mode="before")
    @classmethod
    def _clean_time_badge(cls, v):
        if v is None:
            return None
        s = str(v).strip()
        if not s:
            return None
        if re.search(r"\b(sec|scene|shot|clip|record)\b|\d+(?:\.\d+)?s\b|//", s, re.I):
            return None
        return s.replace("_", " ").strip()[:28]

    @field_validator("calloutText", mode="before")
    @classmethod
    def _coerce_callout(cls, v):
        if isinstance(v, str):
            txt = v.strip()
            return {"text": txt} if txt else None
        return v

    @field_validator("shakeAt", "ripplesAt", mode="before")
    @classmethod
    def _coerce_float_list(cls, v):
        if v is None:
            return []
        if isinstance(v, (int, float)):
            return [float(v)]
        if isinstance(v, list):
            out = []
            for x in v:
                if x is not None:
                    try:
                        out.append(float(x))
                    except (TypeError, ValueError):
                        pass
            return out
        return []


class StickadoxEngine:
    """Orchestrates Stickadox procedural vector animations for stickadox_scene beats."""

    @classmethod
    def is_available(cls) -> bool:
        return (
            shutil.which("node") is not None
            and shutil.which("ffmpeg") is not None
            and STICKADOX_RUNNER.exists()
            and STICKADOX_DIST.exists()
            and PLAYWRIGHT_MODULES.exists()
        )

    @staticmethod
    def _subprocess_kwargs() -> Dict[str, Any]:
        kw: Dict[str, Any] = {}
        if sys.platform == "win32":
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return kw

    @staticmethod
    def extract_relative_word_timings(scene: VisualScene, narration: Optional[NarrationData]) -> List[Dict[str, Any]]:
        """Extracts scene-relative word timestamps from speech.json for lip-sync."""
        if not narration or not narration.words:
            return []
        rel: List[Dict[str, Any]] = []
        for w in narration.words:
            if w.end >= scene.start and w.start <= scene.end:
                rel.append({
                    "word": w.word,
                    "start": round(max(0.0, w.start - scene.start), 3),
                    "end": round(max(0.05, min(scene.duration, w.end - scene.start)), 3),
                })
        return rel

    @classmethod
    def normalize_spec(
        cls,
        raw_spec: Optional[Dict[str, Any]],
        scene: VisualScene,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        style_id: str = "",
        narration: Optional[NarrationData] = None,
    ) -> Dict[str, Any]:
        data = dict(raw_spec or {})
        data["width"] = width
        data["height"] = height
        data["fps"] = fps
        data["duration"] = max(1.5, float(scene.duration or 4.0))
        data["archive_grade"] = "century_old" in (style_id or "").lower()
        if isinstance(data.get("hudConfig"), dict):
            hc = dict(data["hudConfig"])
            if "widget" in hc and "type" not in hc:
                hc["type"] = hc["widget"]
            if hc.get("type") == "TrajectoryMap":
                hc["type"] = "StatBar"
            if "title" in hc and "header" not in hc:
                hc["header"] = hc["title"]
            for k in ("header", "title", "label", "subHeader", "subject", "leftLabel", "rightLabel"):
                if isinstance(hc.get(k), str):
                    hc[k] = hc[k].replace("_", " ").strip()
            if data.get("template") == "BlueprintHud" and hc.get("type") == "StatBar" and not hc.get("readout"):
                num_m = re.search(r"(\$[\d,]+(?:\.\d+)?(?:\s*(?:billion|million|thousand))?|\d+(?:\s*[-–]\s*\d+)?\s*%)", scene.narration_excerpt or "", re.I)
                if num_m:
                    hc["readout"] = num_m.group(1).strip()
            data["hudConfig"] = hc
        # Strict timeBadge grounding: drop hallucinated years not present in narration or subject
        tb = data.get("timeBadge")
        if isinstance(tb, str) and tb.strip():
            tb_years = re.findall(r"\b(1[5-9]\d{2}|20[0-2]\d)\b", tb)
            src_txt = f"{scene.narration_excerpt or ''} {scene.visual_subject or ''} {scene.visual_description or ''}"
            if tb_years and not any(y in src_txt for y in tb_years):
                data["timeBadge"] = None
        if narration:
            data["wordTimings"] = cls.extract_relative_word_timings(scene, narration)
        validated = StickadoxSceneSpec.model_validate(data)
        return validated.model_dump()

    @classmethod
    def infer_spec(
        cls,
        scene: VisualScene,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        style_id: str = "",
        narration: Optional[NarrationData] = None,
    ) -> Dict[str, Any]:
        """Deterministic fallback Stickadox spec when LLM direction is unavailable."""
        text = f"{scene.visual_subject} {scene.visual_description} {scene.narration_excerpt}".lower()
        is_archival = "century_old" in (style_id or "").lower()
        hud_type = "StatBar"
        tpl = "BlueprintHud"
        env = "blueprint_grid"
        short_title = " ".join((scene.visual_subject or "KEY MECHANISM").split()[:5]).upper()
        year_m = re.search(r"\b(1[789]\d{2}|20[0-2]\d)\b", scene.narration_excerpt or "")
        hud_cfg: Optional[Dict[str, Any]] = {"type": hud_type, "header": short_title, "widget": hud_type, "title": short_title}

        chars: List[Dict[str, Any]] = []
        if re.search(r"\b(versus|vs\.?|traded places|whereas|compared|contrast|export)\b", text):
            tpl = "VerdictCards"
            hud_cfg = {
                "header": short_title,
                "leftLabel": "POLICY A",
                "rightLabel": "POLICY B",
                "leftIcon": "check",
                "rightIcon": "x",
            }
        elif re.search(r"\b(run|race|marathon|leader|official|engineer|worker|farmer|landlord)\b", text):
            tpl = "SideStage"
            env = "boardroom" if "official" in text or "minister" in text or "landlord" in text else "office_desk"
            hud_cfg = None
            is_hist = any(k in f"{style_id or ''}".lower() for k in ("century_old", "history", "archival"))
            chars = [{
                "id": "lead_1",
                "preset": "scholar_historian" if is_hist else ("executive_suit" if ("official" in text or "landlord" in text) else "protagonist_orange"),
                "x": 540,
                "y": 1320,
                "scale": 1.45,
                "facing": "right",
                "pose": "run" if "run" in text or "marathon" in text else "point",
                "expression": "shocked" if "crisis" in text or "crash" in text else "neutral",
                "mouthMode": "talk_cadence",
            }]
        elif re.search(r"\b(secret|classified|flaw|crony|monopoly|law|decree|act|certificate|dossier|report)\b", text):
            tpl = "CaseFileDossier"
            hud_cfg = {
                "fileNum": "FILE 01",
                "header": short_title,
                "subHeader": year_m.group(1) if year_m else "ARCHIVAL RECORD",
                "subject": short_title,
                "status": "STATUS: OPEN",
            }
        elif re.search(r"\b(waveform|radio|signal|speech|voice|spike|crash|inflation)\b", text):
            hud_type = "WaveformSpike"
            hud_cfg = {"type": hud_type, "header": short_title, "widget": hud_type, "title": short_title}

        raw = {
            "template": tpl,
            "environment": env,
            "particleMode": "dust",
            "timeBadge": year_m.group(1) if year_m else None,
            "calloutText": {"text": short_title, "color": "#FFBA6B", "y": 240},
            "characters": chars,
            "hudConfig": hud_cfg,
            "sfxEvents": [{"time": 0.25, "preset": "tick"}],
        }
        return cls.normalize_spec(raw, scene, width=width, height=height, fps=fps, style_id=style_id, narration=narration)

    @classmethod
    def direct_scene_with_llm(
        cls,
        scene: VisualScene,
        story_context: str = "",
        style_id: str = "",
        engine=None,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        narration: Optional[NarrationData] = None,
        recent_templates: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Directs a stickadox_scene beat via Groq/Gemini and validates against StickadoxSceneSpec."""
        if engine is None:
            return cls.infer_spec(scene, width=width, height=height, fps=fps, style_id=style_id, narration=narration)

        recent_note = (
            f"Do NOT repeat any of these recently used templates if another fits: {', '.join(recent_templates[-3:])}."
            if recent_templates
            else ""
        )
        system_prompt = (
            "You are a Stickadox Documentary Animation Director. Output ONLY raw JSON.\n"
            f"Visual style: {style_id or 'default'}. {recent_note}\n"
            "Design an animation that LITERALLY illustrates the spoken narration using the full Stickadox engine schema:\n"
            "1. 'SideStage' (1-2 animated 2D characters on a stage with motion tracks):\n"
            "   - Set environment (boardroom, office_desk, city_night, war_beach, classroom, cafe_abandoned, home_table)\n"
            "   - Set characters: [{id:'c1', preset, x:350..750, y:1250..1360, scale:1.35, facing:'left'|'right', pose, expression, mouthMode:'talk_cadence'}]\n"
            "   - Optional tracks: [{targetId:'c1', prop:'x', from:320, to:580, startOffset:0.2, endOffset:2.5, ease:'easeOut'}]\n"
            "2. 'EcuReaction' (dramatic character close-up with lip-sync + optional thoughtCloud):\n"
            "   - Set 1 character + hudConfig: {thoughtCloud: {text:'SHORT THOUGHT', triggerOffset:0.6}}\n"
            "3. 'PovInsert' (first-person interactive prop):\n"
            "   - povConfig: {type:'TwoButtons3D', leftLabel:'OPTION A', rightLabel:'OPTION B'} OR {type:'PhotoHold', caption:'...'} OR {type:'WristWatch', topLabel:'DATE', subLabel:'TIME'} OR {type:'CctvGrid'}\n"
            "4. 'VerdictCards' (two tilted comparison cards side-by-side over wooden desk — best for A vs B / trade-offs):\n"
            "   - hudConfig: {header, leftLabel, rightLabel, leftSub, rightSub, leftIcon:'check'|'x'|'scale'|'chart', rightIcon:'check'|'x'|'scale'|'chart'}\n"
            "5. 'CaseFileDossier' (opening Manila folder + summary + metadata + stamp — best for laws, decrees, flaws, cronyism):\n"
            "   - hudConfig: {fileNum:'FILE 01', header, subHeader, subject, status, stamp}\n"
            "6. 'BlueprintHud' (ONLY for concrete numeric stats or signal spikes):\n"
            "   - hudConfig: {type:'StatBar', label:'SHORT METRIC', fromPct:10, toPct:88, readout:'$34,000'} OR {type:'WaveformSpike', header:'...'}\n"
            "   - NEVER use TrajectoryMap or SecretLocks.\n"
            "7. 'TitleHook' (bold headline hook with optional character) or 'SplitDilemma' (split-screen contrast).\n\n"
            "STRICT RULES:\n"
            "- Only put a year in timeBadge if that EXACT year is spoken in the narration; otherwise null. Never put scene numbers or durations.\n"
            "- Never use underscores in titles/labels.\n"
            f"Valid templates: {', '.join(VALID_TEMPLATES)}\n"
            f"Valid environments: {', '.join(VALID_ENVIRONMENTS)}\n"
            f"Valid character presets: {', '.join(VALID_PRESETS)}\n"
            "For history/archival projects, ALWAYS prefer 'scholar_historian' as the animated narrator host!\n"
            f"Valid poses: {', '.join(VALID_POSES)}\n"
            f"Valid expressions: {', '.join(VALID_EXPRESSIONS)}\n"
            f"Valid sfxEvents presets: {', '.join(VALID_SFX)}\n"
        )
        dir_ctx = ""
        dshot = getattr(scene, "director_shot", None)
        if dshot is not None:
            actors_s = ", ".join(
                f"{a.name} ({a.preset}, pose={a.pose}, expr={a.expression}, pos={a.position})"
                for a in (getattr(dshot, "actors", None) or [])
            )
            labels_s = ", ".join(getattr(dshot, "labels", None) or [])
            props_s = ", ".join(getattr(dshot, "props", None) or [])
            dir_ctx = (
                f"Director Composition: {dshot.composition}\n"
                f"Director Actors: {actors_s}\n"
                f"Director Props: {props_s}\n"
                f"Director Labels: {labels_s}\n"
            )
        user_prompt = (
            f"Scene ({scene.duration:.2f}s)\n"
            f"Story Context: {(story_context or '')[:400]}\n"
            f"Narration: {scene.narration_excerpt}\n"
            f"Visual Subject: {scene.visual_subject}\n"
            f"Visual Description: {scene.visual_description}\n"
            f"{dir_ctx}"
            "Return JSON with keys: template, environment, particleMode, timeBadge, calloutText, characters, tracks, hudConfig, povConfig, splitConfig, shakeAt, sfxEvents."
        )
        try:
            raw = engine.generate_text(
                prompt=user_prompt,
                system_prompt=system_prompt,
                temperature=0.25,
                max_tokens=800,
            )
            parsed = engine.repair_and_parse_json(raw)
            if isinstance(parsed, dict):
                return cls.normalize_spec(parsed, scene, width=width, height=height, fps=fps, style_id=style_id, narration=narration)
        except Exception as e:
            print(f"[StickadoxEngine] Director fallback for scene #{scene.scene_id}: {e}")
        return cls.infer_spec(scene, width=width, height=height, fps=fps, style_id=style_id, narration=narration)

    @classmethod
    def render_all_stickadox_scenes(
        cls,
        scenes: List[VisualScene],
        stickadox_dir: Path,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        style_id: str = "",
        narration: Optional[NarrationData] = None,
        force: bool = False,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> int:
        stick_scenes = [s for s in scenes if s.is_stickadox_scene]
        if not stick_scenes or not cls.is_available():
            return 0

        stickadox_dir.mkdir(parents=True, exist_ok=True)
        jobs: List[Dict[str, Any]] = []
        pending: Dict[str, tuple[VisualScene, Path, str]] = {}
        done = 0
        total = len(stick_scenes)

        recent_sigs: List[tuple] = []
        alt_cycle = [
            ("SideStage", None),
            ("VerdictCards", None),
            ("PovInsert", None),
            ("CaseFileDossier", None),
            ("EcuReaction", None),
            ("BlueprintHud", "StatBar"),
        ]
        alt_idx = 0

        for sc in stick_scenes:
            spec = cls.normalize_spec(
                sc.stickadox_spec or cls.infer_spec(sc, width=width, height=height, fps=fps, style_id=style_id, narration=narration),
                sc, width=width, height=height, fps=fps, style_id=style_id, narration=narration,
            )
            hc = spec.get("hudConfig") or {}
            cur_sig = (spec.get("template"), hc.get("type") if spec.get("template") == "BlueprintHud" else None)
            if cur_sig in recent_sigs[-3:]:
                for _ in range(len(alt_cycle)):
                    nxt_tpl, nxt_hud = alt_cycle[alt_idx % len(alt_cycle)]
                    alt_idx += 1
                    if (nxt_tpl, nxt_hud) not in recent_sigs[-3:]:
                        spec["template"] = nxt_tpl
                        short_subj = " ".join((sc.visual_subject or "ARCHIVAL RECORD").split()[:6]).upper()
                        if nxt_tpl == "CaseFileDossier":
                            spec["hudConfig"] = {
                                "fileNum": "FILE 01",
                                "header": short_subj,
                                "subHeader": spec.get("timeBadge") or "ARCHIVAL RECORD",
                                "subject": short_subj,
                                "status": "STATUS: OPEN",
                            }
                        elif nxt_tpl == "VerdictCards":
                            spec["hudConfig"] = {
                                "header": short_subj,
                                "leftLabel": "LEGACY MODEL",
                                "rightLabel": "NEW STRATEGY",
                                "leftIcon": "x",
                                "rightIcon": "check",
                            }
                        elif nxt_tpl == "PovInsert":
                            spec["povConfig"] = {"type": "TwoButtons3D", "leftLabel": "PROTECT", "rightLabel": "REFORM", "hoverSide": "right"}
                        elif nxt_tpl in ("SideStage", "EcuReaction") and not spec.get("characters"):
                            spec["environment"] = "boardroom" if nxt_tpl == "SideStage" else "office_desk"
                            spec["characters"] = [{
                                "id": "lead_1",
                                "preset": "scholar_historian" if any(k in f"{style_id or ''}".lower() for k in ("century_old", "history", "archival")) else "executive_suit",
                                "x": 540,
                                "y": 1320,
                                "scale": 1.45,
                                "facing": "right",
                                "pose": "point",
                                "expression": "neutral",
                                "mouthMode": "talk_cadence",
                            }]
                        elif nxt_tpl == "BlueprintHud" and nxt_hud:
                            new_hc = dict(hc)
                            new_hc["type"] = nxt_hud
                            new_hc["widget"] = nxt_hud
                            spec["hudConfig"] = new_hc
                        cur_sig = (nxt_tpl, nxt_hud)
                        break
            recent_sigs.append(cur_sig)
            sc.stickadox_spec = spec
            out_mp4 = (stickadox_dir / f"stickadox_{sc.scene_id}.mp4").resolve()
            hash_file = out_mp4.with_suffix(".mp4.sha256")
            digest = hashlib.sha256(json.dumps(spec, sort_keys=True).encode("utf-8")).hexdigest()[:16]

            if not force and out_mp4.exists() and out_mp4.stat().st_size > 0 and hash_file.exists() and hash_file.read_text(encoding="utf-8").strip() == digest:
                sc.stickadox_video_path = str(out_mp4)
                sc.generation_status = "generated"
                done += 1
            else:
                jobs.append({"scene_id": sc.scene_id, "spec": spec, "output": str(out_mp4)})
                pending[sc.scene_id] = (sc, hash_file, digest)

        if not jobs:
            if progress_callback:
                progress_callback(total, total, f"All {done} Stickadox animation(s) loaded from cache.")
            return done

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as mf:
            json.dump(jobs, mf, indent=2)
            manifest_path = Path(mf.name)

        log_lines: List[str] = []
        try:
            proc = subprocess.Popen(
                ["node", str(STICKADOX_RUNNER), "--manifest", str(manifest_path)],
                cwd=str(ENGINES_DIR.parent.parent),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                **cls._subprocess_kwargs(),
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    evt = json.loads(line)
                    sid = evt.get("scene_id")
                    if sid in pending and evt.get("status") == "ok":
                        sc_obj, h_file, digest = pending[sid]
                        sc_obj.stickadox_video_path = evt["path"]
                        sc_obj.generation_status = "generated"
                        h_file.write_text(digest, encoding="utf-8")
                        done += 1
                        if progress_callback:
                            progress_callback(done, total, f"Rendered Stickadox animation {done}/{total} (Scene #{sid})")
                except json.JSONDecodeError:
                    log_lines.append(line)
                    if len(log_lines) > 20:
                        log_lines.pop(0)
            ret = proc.wait(timeout=max(300, len(jobs) * 180))
            if ret != 0:
                tail = " | ".join(log_lines[-5:])
                raise RuntimeError(f"Stickadox batch render exited with code {ret}" + (f": {tail}" if tail else ""))
        finally:
            manifest_path.unlink(missing_ok=True)

        return done

    @classmethod
    def render_overlay_scenes(
        cls,
        scenes: List[VisualScene],
        overlays_dir: Path,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        style_id: str = "",
        narration: Optional[NarrationData] = None,
        force: bool = False,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> int:
        """Renders transparent VP9 alpha overlays (.webm) for scenes with stickadox overlay_specs."""
        ovl_scenes = [
            s for s in scenes
            if getattr(s, "overlay_specs", None)
            and any((ov.get("engine") == "stickadox") for ov in s.overlay_specs if isinstance(ov, dict))
        ]
        if not ovl_scenes or not cls.is_available():
            return 0

        overlays_dir.mkdir(parents=True, exist_ok=True)
        jobs: List[Dict[str, Any]] = []
        pending: Dict[str, tuple[VisualScene, Path, str]] = {}
        done = 0
        total = len(ovl_scenes)

        for sc in ovl_scenes:
            raw_ovl = next((ov for ov in sc.overlay_specs if isinstance(ov, dict) and ov.get("engine") == "stickadox"), {})
            spec = cls.normalize_spec(
                {**raw_ovl, "transparent": True},
                sc,
                width=width,
                height=height,
                fps=fps,
                style_id=style_id,
                narration=narration,
            )
            out_webm = (overlays_dir / f"overlay_{sc.scene_id}.webm").resolve()
            hash_file = out_webm.with_suffix(".webm.sha256")
            digest = hashlib.sha256(json.dumps(spec, sort_keys=True).encode("utf-8")).hexdigest()[:16]

            if not force and out_webm.exists() and out_webm.stat().st_size > 0 and hash_file.exists() and hash_file.read_text(encoding="utf-8").strip() == digest:
                sc.overlay_video_path = str(out_webm)
                done += 1
            else:
                jobs.append({"scene_id": sc.scene_id, "spec": spec, "output": str(out_webm)})
                pending[sc.scene_id] = (sc, hash_file, digest)

        if not jobs:
            if progress_callback:
                progress_callback(total, total, f"All {done} Stickadox overlay(s) loaded from cache.")
            return done

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as mf:
            json.dump(jobs, mf, indent=2)
            manifest_path = Path(mf.name)

        log_lines: List[str] = []
        try:
            proc = subprocess.Popen(
                ["node", str(STICKADOX_RUNNER), "--manifest", str(manifest_path)],
                cwd=str(ENGINES_DIR.parent.parent),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                **cls._subprocess_kwargs(),
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    evt = json.loads(line)
                    sid = evt.get("scene_id")
                    if sid in pending and evt.get("status") == "ok":
                        sc_obj, h_file, digest = pending[sid]
                        sc_obj.overlay_video_path = evt["path"]
                        h_file.write_text(digest, encoding="utf-8")
                        done += 1
                        if progress_callback:
                            progress_callback(done, total, f"Rendered Stickadox overlay {done}/{total} (Scene #{sid})")
                except json.JSONDecodeError:
                    log_lines.append(line)
                    if len(log_lines) > 20:
                        log_lines.pop(0)
            ret = proc.wait(timeout=max(300, len(jobs) * 180))
            if ret != 0:
                tail = " | ".join(log_lines[-5:])
                raise RuntimeError(f"Stickadox overlay render exited with code {ret}" + (f": {tail}" if tail else ""))
        finally:
            manifest_path.unlink(missing_ok=True)

        return done

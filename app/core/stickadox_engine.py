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
    "BlueprintHud", "PovInsert", "SplitDilemma", "OutroCard",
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
    "executive_suit", "partner_purple",
)
VALID_POSES = ("idle", "walk", "run", "swim", "float_back", "crawl", "point", "wave", "sit", "panic")
VALID_EXPRESSIONS = ("neutral", "happy", "shocked", "terrified", "sad", "angry", "alien")
VALID_MOUTHS = ("closed", "smile", "frown", "o_gasp", "squiggle", "talk_cadence")
VALID_HUDS = (
    "StatBar", "TrajectoryMap", "DnaHelix", "TargetReticle",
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

        if re.search(r"\b(secret|lock|classified|hidden|banned|corrupt|monopoly)\b", text):
            hud_type = "SecretLocks"
        elif re.search(r"\b(waveform|radio|signal|speech|voice|spike|crash|inflation)\b", text):
            hud_type = "WaveformSpike"
        elif re.search(r"\b(casualt|death|million|population|workers|grid|100)\b", text):
            hud_type = "CasualtyGrid"

        chars: List[Dict[str, Any]] = []
        if not is_archival and re.search(r"\b(run|race|marathon|leader|official|engineer|worker|farmer)\b", text):
            tpl = "SideStage"
            env = "boardroom" if "official" in text or "minister" in text else "office_desk"
            chars = [{
                "id": "lead_1",
                "preset": "executive_suit" if "official" in text else "protagonist_orange",
                "x": 540,
                "y": 1320,
                "scale": 1.45,
                "facing": "right",
                "pose": "run" if "run" in text or "marathon" in text else "point",
                "expression": "shocked" if "crisis" in text or "crash" in text else "neutral",
                "mouthMode": "talk_cadence",
            }]

        short_title = " ".join((scene.visual_subject or "KEY MECHANISM").split()[:5]).upper()
        year_m = re.search(r"\b(1[789]\d{2}|20[0-2]\d)\b", text)
        raw = {
            "template": tpl,
            "environment": env,
            "particleMode": "dust",
            "timeBadge": year_m.group(1) if year_m else None,
            "calloutText": {"text": short_title, "color": "#FFBA6B", "y": 240},
            "characters": chars,
            "hudConfig": {"widget": hud_type, "title": short_title} if tpl == "BlueprintHud" else None,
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
    ) -> Dict[str, Any]:
        """Directs a stickadox_scene beat via Groq/Gemini and validates against StickadoxSceneSpec."""
        if engine is None:
            return cls.infer_spec(scene, width=width, height=height, fps=fps, style_id=style_id, narration=narration)

        is_archival = "century_old" in (style_id or "").lower()
        archival_rule = (
            "IMPORTANT: Visual style is 'century_old_photograph'. Use diagrammatic templates ONLY "
            "('BlueprintHud' or 'TitleHook') with environment 'blueprint_grid' and NO modern stickman characters."
            if is_archival
            else "Use rich StickCharacter poses/expressions, SideStage, EcuReaction, BlueprintHud, or PovInsert."
        )
        system_prompt = (
            "You are a Stickadox Procedural Vector Animation Director. Output ONLY raw JSON.\n"
            f"{archival_rule}\n"
            f"Valid templates: {', '.join(VALID_TEMPLATES)}\n"
            f"Valid environments: {', '.join(VALID_ENVIRONMENTS)}\n"
            f"Valid HUD widgets (for BlueprintHud hudConfig.widget): {', '.join(VALID_HUDS)}\n"
            f"Valid character presets: {', '.join(VALID_PRESETS)}\n"
            f"Valid poses: {', '.join(VALID_POSES)}\n"
            f"Valid expressions: {', '.join(VALID_EXPRESSIONS)}\n"
            f"Valid sfxEvents presets: {', '.join(VALID_SFX)}\n"
        )
        user_prompt = (
            f"Scene #{scene.scene_id} ({scene.duration:.2f}s)\n"
            f"Story Context: {(story_context or '')[:400]}\n"
            f"Narration: {scene.narration_excerpt}\n"
            f"Visual Subject: {scene.visual_subject}\n"
            f"Visual Description: {scene.visual_description}\n"
            "Return JSON with keys: template, environment, particleMode, timeBadge, calloutText, characters, hudConfig, shakeAt, sfxEvents."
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

        for sc in stick_scenes:
            spec = cls.normalize_spec(
                sc.stickadox_spec or cls.infer_spec(sc, width=width, height=height, fps=fps, style_id=style_id, narration=narration),
                sc, width=width, height=height, fps=fps, style_id=style_id, narration=narration,
            )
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

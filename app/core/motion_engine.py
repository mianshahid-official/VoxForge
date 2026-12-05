"""
Tier-1 Documentary Motion Graphics Engine for Script Beanie.
Renders animated .mp4 clips via Playwright + FFmpeg for:
  - #1 Animated Newspaper & Document Callouts ("Highlighter Effect")
  - #9 Redacted / Declassified Document Reveal
  - #5 Period-Accurate Animated Timelines & Stat Counters
"""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.models.scene import VisualScene

ENGINES_DIR = Path(__file__).resolve().parent.parent / "engines"
MOTION_RUNNER = ENGINES_DIR / "render_motion_scene.mjs"
PLAYWRIGHT_MODULES = ENGINES_DIR / "mapcast" / "node_modules"

_RE_REDACTED = re.compile(
    r"\b(secret|classified|cover[- ]?up|suppressed|censored|banned|padlocked|martial law|confidential|hidden|regime|decree)\b",
    re.I,
)
_RE_YEAR = re.compile(r"\b(1[5-9]\d{2}|20[0-2]\d)\b")
_RE_NUM = re.compile(r"(\$?\d[\d,]*(?:\.\d+)?)\s*(%|percent|billion|million|thousand|x)?", re.I)


class MotionGraphicsEngine:
    """Orchestrates headless Playwright rendering for Tier-1 document & stat scenes."""

    @classmethod
    def is_available(cls) -> bool:
        return (
            shutil.which("node") is not None
            and shutil.which("ffmpeg") is not None
            and MOTION_RUNNER.exists()
            and PLAYWRIGHT_MODULES.exists()
        )

    @staticmethod
    def _subprocess_kwargs() -> Dict[str, Any]:
        kw: Dict[str, Any] = {}
        if sys.platform == "win32":
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return kw

    @staticmethod
    def build_motion_spec(scene: VisualScene, width: int = 1280, height: int = 720, fps: int = 24) -> Dict[str, Any]:
        """Builds a deterministic Tier-1 motion graphic spec from a VisualScene."""
        dur = max(1.5, float(scene.duration or 4.0))
        mod = getattr(scene, "visual_modality", "cinematic_scene")
        text = f"{scene.visual_subject} {scene.visual_description} {scene.narration_excerpt}"
        headline = (scene.visual_subject or "ARCHIVAL RECORD").strip()[:68].upper()
        quote = (scene.narration_excerpt or scene.visual_description or scene.visual_subject or "").strip()[:180]
        years = sorted({int(y) for y in _RE_YEAR.findall(text)})

        if mod in ("data_counter", "infographic_chart"):
            # Extract up to 2 comparison numbers or year timeline
            target_val = 0
            prefix = ""
            suffix = ""
            metric_label = (scene.visual_subject or "KEY METRIC")[:42]
            for m in _RE_NUM.finditer(text):
                raw_num = m.group(1)
                unit = (m.group(2) or "").strip()
                if raw_num.startswith("$"):
                    prefix = "$"
                clean_digits = raw_num.lstrip("$").replace(",", "")
                try:
                    val = float(clean_digits)
                except ValueError:
                    continue
                if 1500 <= val <= 2030 and not prefix and not unit:
                    continue  # skip bare years
                target_val = int(round(val))
                if unit:
                    suffix = "%" if unit.lower() in ("%", "percent") else f" {unit}"
                break

            bars = []
            if target_val > 0:
                bars.append({"label": "PEAK / TARGET", "pct": 92, "display": f"{prefix}{target_val:,}{suffix}"})
                bars.append({"label": "BASELINE", "pct": 24, "display": f"{prefix}{max(1, target_val // 4):,}{suffix}"})

            return {
                "kind": "stat_timeline",
                "width": width,
                "height": height,
                "fps": fps,
                "duration": dur,
                "headline": headline,
                "metric_label": metric_label,
                "target_value": target_val,
                "prefix": prefix,
                "suffix": suffix,
                "start_year": years[0] if len(years) >= 2 else None,
                "end_year": years[-1] if len(years) >= 2 else None,
                "bars": bars,
            }

        if _RE_REDACTED.search(text):
            stamp = "MARTIAL LAW" if "martial law" in text.lower() else ("DECLASSIFIED" if "secret" in text.lower() or "classified" in text.lower() else "APPROVED")
            return {
                "kind": "redacted_reveal",
                "width": width,
                "height": height,
                "fps": fps,
                "duration": dur,
                "headline": headline,
                "quote": quote,
                "stamp": stamp,
            }

        year_tag = str(years[0]) if years else "ARCHIVE"
        return {
            "kind": "document_highlighter",
            "width": width,
            "height": height,
            "fps": fps,
            "duration": dur,
            "source": f"ARCHIVAL GAZETTE • {year_tag}",
            "headline": headline,
            "quote": quote,
            "subtext": f"Record #{scene.scene_id}",
        }

    @classmethod
    def render_all_motion_scenes(
        cls,
        scenes: List[VisualScene],
        motion_dir: Path,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        force: bool = False,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> int:
        motion_scenes = [s for s in scenes if s.is_motion_scene]
        if not motion_scenes or not cls.is_available():
            return 0

        motion_dir.mkdir(parents=True, exist_ok=True)
        jobs: List[Dict[str, Any]] = []
        pending: Dict[str, tuple[VisualScene, Path, str]] = {}
        done = 0
        total = len(motion_scenes)

        for sc in motion_scenes:
            spec = sc.motion_spec or cls.build_motion_spec(sc, width=width, height=height, fps=fps)
            sc.motion_spec = spec
            out_mp4 = (motion_dir / f"motion_{sc.scene_id}.mp4").resolve()
            hash_file = out_mp4.with_suffix(".mp4.sha256")
            digest = hashlib.sha256(json.dumps(spec, sort_keys=True).encode("utf-8")).hexdigest()[:16]

            if not force and out_mp4.exists() and out_mp4.stat().st_size > 0 and hash_file.exists() and hash_file.read_text(encoding="utf-8").strip() == digest:
                sc.motion_video_path = str(out_mp4)
                sc.generation_status = "generated"
                done += 1
            else:
                jobs.append({"scene_id": sc.scene_id, "spec": spec, "output": str(out_mp4)})
                pending[sc.scene_id] = (sc, hash_file, digest)

        if not jobs:
            if progress_callback:
                progress_callback(total, total, f"All {done} document/stat animation(s) loaded from cache.")
            return done

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as mf:
            json.dump(jobs, mf, indent=2)
            manifest_path = Path(mf.name)

        log_lines: List[str] = []
        try:
            proc = subprocess.Popen(
                ["node", str(MOTION_RUNNER), "--manifest", str(manifest_path)],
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
                        sc_obj.motion_video_path = evt["path"]
                        sc_obj.generation_status = "generated"
                        h_file.write_text(digest, encoding="utf-8")
                        done += 1
                        if progress_callback:
                            progress_callback(done, total, f"Rendered documentary graphic {done}/{total} (Scene #{sid})")
                except json.JSONDecodeError:
                    log_lines.append(line)
                    if len(log_lines) > 20:
                        log_lines.pop(0)
            ret = proc.wait(timeout=max(300, len(jobs) * 120))
            if ret != 0:
                tail = " | ".join(log_lines[-5:])
                raise RuntimeError(f"Motion graphics render exited with code {ret}" + (f": {tail}" if tail else ""))
        finally:
            manifest_path.unlink(missing_ok=True)

        return done

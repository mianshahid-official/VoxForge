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
            # Extract start_value -> target_value progression (or single target_value)
            extracted_vals: List[tuple[int, str, str]] = []
            metric_label = (scene.visual_subject or "KEY METRIC")[:42]
            for m in _RE_NUM.finditer(text):
                raw_num = m.group(1)
                unit = (m.group(2) or "").strip()
                p_fix = "$" if raw_num.startswith("$") else ""
                clean_digits = raw_num.lstrip("$").replace(",", "")
                try:
                    val = float(clean_digits)
                except ValueError:
                    continue
                if 1500 <= val <= 2030 and not p_fix and not unit:
                    continue  # skip bare years
                s_fix = ("%" if unit.lower() in ("%", "percent") else f" {unit}") if unit else ""
                extracted_vals.append((int(round(val)), p_fix, s_fix))

            if len(extracted_vals) >= 2:
                start_val = extracted_vals[0][0]
                target_val, prefix, suffix = extracted_vals[-1]
                if not suffix:
                    suffix = extracted_vals[0][2]
                if not prefix:
                    prefix = extracted_vals[0][1]
            elif len(extracted_vals) == 1:
                start_val = 0
                target_val, prefix, suffix = extracted_vals[0]
            else:
                start_val, target_val, prefix, suffix = 0, 0, "", ""

            bars = []
            if target_val > 0:
                bars.append({"label": "PEAK / TARGET", "pct": 92, "display": f"{prefix}{target_val:,}{suffix}"})
                base_val = start_val if start_val > 0 else max(1, target_val // 4)
                base_pct = max(8, min(85, int(round((base_val / max(1, target_val)) * 92))))
                bars.append({"label": "BASELINE", "pct": base_pct, "display": f"{prefix}{base_val:,}{suffix}"})

            return {
                "kind": "stat_timeline",
                "width": width,
                "height": height,
                "fps": fps,
                "duration": dur,
                "headline": headline,
                "metric_label": metric_label,
                "start_value": start_val,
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
            "subtext": f"Archive • {year_tag}" if years else "",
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
        motion_scenes = [s for s in scenes if s.is_motion_scene or isinstance(getattr(s, "motion_spec", None), dict)]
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

    @classmethod
    def direct_custom_html_with_llm(
        cls,
        scene: VisualScene,
        story_context: str = "",
        style_id: str = "",
        engine=None,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        language: str = "en",
    ) -> Dict[str, Any]:
        """
        Sends narration, context, and visual style to Groq/Gemini and returns a
        self-contained {kind: 'custom_html', html: ...} spec rendered deterministically by Playwright.
        """
        dur = max(1.5, float(scene.duration or 4.0))
        if engine is None:
            return cls.build_motion_spec(scene, width=width, height=height, fps=fps)

        is_archival = "century_old" in (style_id or "").lower()
        palette_rule = (
            "BRIGHT LIGHT-GALLERY PARCHMENT PALETTE (matching ref-history documentary style): "
            "ALWAYS use a bright light-grey/cream gallery backdrop (#E6E0D4 -> #D8D1C4) with a crisp warm parchment card (#F6EEDC, soft drop shadow, thin sepia border #8C7A60), "
            "dark sepia ink (#23170D), archival crimson (#B93632) for highlights/circles/stamps, and muted brass (#9A6B2F). "
            "PREFER clean documentary card layouts matching the narration: CalendarPage (month/year header + day grid + red circle on date), NumberedList (1..4 crisp items with checkmarks), ParchmentLetter (wax seal + lines), ClockDial (elapsed time), or LedgerTable (debts/enemies). "
            "NEVER use dark black/brown full-screen backgrounds. Use Georgia / Courier New fonts."
            if is_archival
            else f"Match visual style '{style_id or 'editorial_documentary'}' with bright, high-contrast documentary colors."
        )
        system_prompt = (
            "You are a World-Class Documentary Motion Graphics & SVG Animation Designer (like Vox, Johnny Harris, and Stickadox).\n"
            f"Create a self-contained animated HTML5/CSS3/SVG scene at EXACTLY {width}x{height}px lasting {dur:.2f}s.\n"
            f"{palette_rule}\n\n"
            "STRICT TECHNICAL & DESIGN RULES:\n"
            "1. Output ONLY raw valid HTML starting with <!DOCTYPE html> and ending with </html> (no markdown fences, no commentary).\n"
            f"2. Root layout MUST center content inside a padded safe-area ({width}x{height}px, overflow: hidden, box-sizing: border-box, padding: 56px 72px, display: flex, align-items: center, justify-content: center). NEVER shove cards/charts to one side leaving half the screen empty, and NEVER clip text, papers, stamps, or gears off any screen edge.\n"
            "3. ZERO external URLs, ZERO Google Fonts links, ZERO <img> tags, ZERO fetch/network calls.\n"
            "4. ALL motion MUST use CSS @keyframes animations (with animation-fill-mode: forwards; timed within 0s to "
            f"{dur:.2f}s) so Playwright's document.getAnimations() scrubber can step every frame deterministically. Do NOT use setInterval/requestAnimationFrame.\n"
            "5. NEVER leave the screen blank/empty at t=0s or rely on late animation-delay (>0.6s) with opacity:0. Primary backdrop & container must be visible immediately, and secondary elements (bars filling, gears spinning, needles rising, seals stamping, paths drawing) must keep animating continuously across the clip so it never looks like a static image.\n"
            "6. NO SUBTITLES: NEVER render a bottom subtitle bar, lower-third transcript, or quote the full spoken sentence inside the HTML. Subtitles are handled separately. Only use crisp, large 1-5 word labels/headers (>= 24px body, >= 42px headers).\n"
            "7. MATHEMATICAL PRECISION: Any chart, bar, or gauge MUST have mathematically accurate widths/heights matching its axis ticks and printed number (e.g., if '$34,000' is shown on a '$0-$40,000' bar, the bar fill MUST be 85% and pass the $30,000 tick).\n"
            "8. Visually illustrate the EXACT spoken narration using clean, bold custom inline <svg> illustrations (silhouettes, gears, vaults, coins, balance scales, animated charts, stamped dossiers). Never draw ugly blob continents, generic padlocks, or 'ORIGIN -> TARGET' dots.\n"
            "9. STRICT GROUNDING: Only display numbers, names, and years ACTUALLY in the narration. NEVER write scene numbers ('SEC 101'), durations ('2.52s'), or invented dates.\n"
            + (
                ""
                if (language or "en").strip().lower().startswith("en")
                else f"10. LANGUAGE RULE (MANDATORY): Write ALL visible on-screen headings, labels, stamps, and chart text strictly in '{language}' (e.g., for German use natural German with proper ä, ö, ü, ß, and clean wrapping so longer words never clip).\n"
            )
        )
        user_prompt = (
            f"Duration: {dur:.2f}s ({width}x{height})\n"
            f"Story Context: {(story_context or '')[:350]}\n"
            f"Spoken Narration: {scene.narration_excerpt}\n"
            f"Visual Subject: {scene.visual_subject}\n"
            f"Visual Description: {scene.visual_description}\n"
            "Generate the complete <!DOCTYPE html>...</html> animation now."
        )
        try:
            raw = engine.generate_text(
                prompt=user_prompt,
                system_prompt=system_prompt,
                temperature=0.35,
                max_tokens=3600,
            )
            txt = (raw or "").strip()
            fence_m = re.search(r"```(?:html)?\s*(<!DOCTYPE html.*?</html>|<html.*?</html>)\s*```", txt, re.I | re.S)
            if fence_m:
                txt = fence_m.group(1).strip()
            else:
                html_m = re.search(r"(<!DOCTYPE html.*?</html>|<html.*?</html>)", txt, re.I | re.S)
                if html_m:
                    txt = html_m.group(1).strip()
            txt = re.sub(r"```(?:html)?", "", txt, flags=re.I).strip()
            if "<html" in txt.lower() and ("<svg" in txt.lower() or "<div" in txt.lower()):
                spec = {
                    "kind": "custom_html",
                    "width": width,
                    "height": height,
                    "fps": fps,
                    "duration": dur,
                    "html": txt,
                }
                qc_errs = cls.check_html_static_qc(txt, dur)
                if qc_errs and engine is not None:
                    spec = cls.repair_custom_html_with_llm(
                        scene=scene,
                        broken_html=txt,
                        errors=qc_errs,
                        style_id=style_id,
                        engine=engine,
                        width=width,
                        height=height,
                        fps=fps,
                    )
                return spec
        except Exception as e:
            print(f"[MotionGraphicsEngine] Custom HTML fallback for scene #{scene.scene_id}: {e}")
        return cls.build_motion_spec(scene, width=width, height=height, fps=fps)

    @staticmethod
    def check_html_static_qc(html: str, dur: float) -> List[str]:
        """Fast static QC on LLM-generated HTML/CSS/SVG before Playwright rendering."""
        errs: List[str] = []
        low = (html or "").lower()
        if "```" in html:
            errs.append("Remove stray markdown code fences (``` or ```html) from HTML.")
        if "requestanimationframe" in low or "setinterval" in low:
            errs.append("Remove requestAnimationFrame/setInterval; use pure CSS @keyframes so Playwright frame stepping works.")
        if re.search(r"<img\b|https?://", low):
            errs.append("Remove external URLs and <img> tags; use inline <svg> only.")
        for m in re.finditer(r"animation-delay\s*:\s*([0-9.]+)\s*s", low):
            try:
                if float(m.group(1)) > min(1.0, dur * 0.35):
                    errs.append(f"animation-delay ({m.group(1)}s) is too late; keep delays <= 0.6s so bars/cards finish animating early.")
                    break
            except ValueError:
                pass
        if "align-items" not in low or "justify-content" not in low:
            errs.append("Root container must center content with display:flex; align-items:center; justify-content:center; padding:56px 72px; box-sizing:border-box.")
        return errs

    @staticmethod
    def check_rendered_mp4_visual_qc(mp4_path: Path, dur: float) -> List[str]:
        """Extracts early & mid frames from rendered MP4 to catch blank screens, static clips, and off-center layouts."""
        errs: List[str] = []
        if not mp4_path.exists() or mp4_path.stat().st_size == 0:
            return ["Output MP4 is missing or empty."]
        try:
            import numpy as np
            from PIL import Image

            with tempfile.TemporaryDirectory(prefix="mot_qc_") as td:
                f1 = Path(td) / "f1.png"
                f2 = Path(td) / "f2.png"
                t1 = 0.2
                t2 = round(min(max(1.0, dur * 0.72), max(1.0, dur - 0.3)), 2)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t1), "-i", str(mp4_path), "-frames:v", "1", str(f1)], check=False)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t2), "-i", str(mp4_path), "-frames:v", "1", str(f2)], check=False)
                if not f2.exists():
                    return ["Failed to extract mid-clip frame from MP4."]
                a2 = np.asarray(Image.open(f2).resize((320, 180)).convert("RGB"), dtype=np.float32)
                center = a2[25:155, 45:275]
                if float(np.std(center)) < 10.0:
                    errs.append("Rendered mid-clip frame is blank/empty (elements stuck at opacity:0 or delayed too late). Make all primary cards/diagrams visible by 0.6s.")
                if f1.exists():
                    a1 = np.asarray(Image.open(f1).resize((320, 180)).convert("RGB"), dtype=np.float32)
                    if float(np.mean(np.abs(a2 - a1))) < 0.75:
                        errs.append("Clip has almost zero visible animation between 0.2s and mid-clip (looks like a static image). Add continuous animated bar fills, stroke-dashoffset paths, or rotating/moving elements.")
        except Exception:
            pass
        return errs

    @classmethod
    def repair_custom_html_with_llm(
        cls,
        scene: VisualScene,
        broken_html: str,
        errors: List[str],
        style_id: str = "",
        engine=None,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        language: str = "en",
    ) -> Dict[str, Any]:
        """Sends a detailed repair prompt with exact QC errors back to Groq/Gemini to fix broken HTML/SVG."""
        dur = max(1.5, float(scene.duration or 4.0))
        if engine is None:
            return cls.build_motion_spec(scene, width=width, height=height, fps=fps)
        err_bullets = "\n".join(f"- {e}" for e in errors)
        lang_keep = (
            ""
            if (language or "en").strip().lower().startswith("en")
            else f" Keep ALL visible on-screen text strictly in '{language}' (do not translate back to English)."
        )
        sys_p = (
            "You are a Senior Motion Graphics & SVG Repair Engineer. Fix the broken HTML/CSS/SVG animation below.\n"
            f"Target: {width}x{height}px, {dur:.2f}s, visual style '{style_id or 'century_old_photograph'}'.\n"
            f"Fix EVERY listed QC error. Keep content centered inside 56px 72px padding, visible from 0s–0.6s, animating smoothly across the clip, with NO markdown fences, NO subtitles, and complete matching labels on every branch/bar.{lang_keep}\n"
            "Output ONLY raw valid <!DOCTYPE html>...</html>."
        )
        usr_p = (
            f"Spoken Narration: {scene.narration_excerpt}\n"
            f"QC ERRORS TO FIX:\n{err_bullets}\n\n"
            f"BROKEN HTML:\n{broken_html[:7000]}"
        )
        try:
            raw = engine.generate_text(prompt=usr_p, system_prompt=sys_p, temperature=0.2, max_tokens=3600)
            txt = (raw or "").strip()
            html_m = re.search(r"(<!DOCTYPE html.*?</html>|<html.*?</html>)", txt, re.I | re.S)
            if html_m:
                txt = html_m.group(1).strip()
            txt = re.sub(r"```(?:html)?", "", txt, flags=re.I).strip()
            if "<html" in txt.lower() and ("<svg" in txt.lower() or "<div" in txt.lower()):
                return {"kind": "custom_html", "width": width, "height": height, "fps": fps, "duration": dur, "html": txt}
        except Exception as e:
            print(f"[MotionGraphicsEngine] Repair failed for scene #{scene.scene_id}: {e}")
        return {"kind": "custom_html", "width": width, "height": height, "fps": fps, "duration": dur, "html": broken_html}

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

    @classmethod
    def direct_custom_html_with_llm(
        cls,
        scene: VisualScene,
        story_context: str = "",
        style_id: str = "",
        engine=None,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        language: str = "en",
    ) -> Dict[str, Any]:
        """
        Sends narration, context, and visual style to Groq/Gemini and returns a
        self-contained {kind: 'custom_html', html: ...} spec rendered deterministically by Playwright.
        """
        dur = max(1.5, float(scene.duration or 4.0))
        if engine is None:
            return cls.build_motion_spec(scene, width=width, height=height, fps=fps)

        is_archival = "century_old" in (style_id or "").lower()
        palette_rule = (
            "BRIGHT LIGHT-GALLERY PARCHMENT PALETTE (matching ref-history documentary style): "
            "ALWAYS use a bright light-grey/cream gallery backdrop (#E6E0D4 -> #D8D1C4) with a crisp warm parchment card (#F6EEDC, soft drop shadow, thin sepia border #8C7A60), "
            "dark sepia ink (#23170D), archival crimson (#B93632) for highlights/circles/stamps, and muted brass (#9A6B2F). "
            "PREFER clean documentary card layouts matching the narration: CalendarPage (month/year header + day grid + red circle on date), NumberedList (1..4 crisp items with checkmarks), ParchmentLetter (wax seal + lines), ClockDial (elapsed time), or LedgerTable (debts/enemies). "
            "NEVER use dark black/brown full-screen backgrounds. Use Georgia / Courier New fonts."
            if is_archival
            else f"Match visual style '{style_id or 'editorial_documentary'}' with bright, high-contrast documentary colors."
        )
        system_prompt = (
            "You are a World-Class Documentary Motion Graphics & SVG Animation Designer (like Vox, Johnny Harris, and Stickadox).\n"
            f"Create a self-contained animated HTML5/CSS3/SVG scene at EXACTLY {width}x{height}px lasting {dur:.2f}s.\n"
            f"{palette_rule}\n\n"
            "STRICT TECHNICAL & DESIGN RULES:\n"
            "1. Output ONLY raw valid HTML starting with <!DOCTYPE html> and ending with </html> (no markdown fences, no commentary).\n"
            f"2. Root layout MUST center content inside a padded safe-area ({width}x{height}px, overflow: hidden, box-sizing: border-box, padding: 56px 72px, display: flex, align-items: center, justify-content: center). NEVER shove cards/charts to one side leaving half the screen empty, and NEVER clip text, papers, stamps, or gears off any screen edge.\n"
            "3. ZERO external URLs, ZERO Google Fonts links, ZERO <img> tags, ZERO fetch/network calls.\n"
            "4. ALL motion MUST use CSS @keyframes animations (with animation-fill-mode: forwards; timed within 0s to "
            f"{dur:.2f}s) so Playwright's document.getAnimations() scrubber can step every frame deterministically. Do NOT use setInterval/requestAnimationFrame.\n"
            "5. NEVER leave the screen blank/empty at t=0s or rely on late animation-delay (>0.6s) with opacity:0. Primary backdrop & container must be visible immediately, and secondary elements (bars filling, gears spinning, needles rising, seals stamping, paths drawing) must keep animating continuously across the clip so it never looks like a static image.\n"
            "6. NO SUBTITLES: NEVER render a bottom subtitle bar, lower-third transcript, or quote the full spoken sentence inside the HTML. Subtitles are handled separately. Only use crisp, large 1-5 word labels/headers (>= 24px body, >= 42px headers).\n"
            "7. MATHEMATICAL PRECISION: Any chart, bar, or gauge MUST have mathematically accurate widths/heights matching its axis ticks and printed number (e.g., if '$34,000' is shown on a '$0-$40,000' bar, the bar fill MUST be 85% and pass the $30,000 tick).\n"
            "8. Visually illustrate the EXACT spoken narration using clean, bold custom inline <svg> illustrations (silhouettes, gears, vaults, coins, balance scales, animated charts, stamped dossiers). Never draw ugly blob continents, generic padlocks, or 'ORIGIN -> TARGET' dots.\n"
            "9. STRICT GROUNDING: Only display numbers, names, and years ACTUALLY in the narration. NEVER write scene numbers ('SEC 101'), durations ('2.52s'), or invented dates.\n"
            + (
                ""
                if (language or "en").strip().lower().startswith("en")
                else f"10. LANGUAGE RULE (MANDATORY): Write ALL visible on-screen headings, labels, stamps, and chart text strictly in '{language}' (e.g., for German use natural German with proper ä, ö, ü, ß, and clean wrapping so longer words never clip).\n"
            )
        )
        user_prompt = (
            f"Duration: {dur:.2f}s ({width}x{height})\n"
            f"Story Context: {(story_context or '')[:350]}\n"
            f"Spoken Narration: {scene.narration_excerpt}\n"
            f"Visual Subject: {scene.visual_subject}\n"
            f"Visual Description: {scene.visual_description}\n"
            "Generate the complete <!DOCTYPE html>...</html> animation now."
        )
        try:
            raw = engine.generate_text(
                prompt=user_prompt,
                system_prompt=system_prompt,
                temperature=0.35,
                max_tokens=3600,
            )
            txt = (raw or "").strip()
            fence_m = re.search(r"```(?:html)?\s*(<!DOCTYPE html.*?</html>|<html.*?</html>)\s*```", txt, re.I | re.S)
            if fence_m:
                txt = fence_m.group(1).strip()
            else:
                html_m = re.search(r"(<!DOCTYPE html.*?</html>|<html.*?</html>)", txt, re.I | re.S)
                if html_m:
                    txt = html_m.group(1).strip()
            txt = re.sub(r"```(?:html)?", "", txt, flags=re.I).strip()
            if "<html" in txt.lower() and ("<svg" in txt.lower() or "<div" in txt.lower()):
                spec = {
                    "kind": "custom_html",
                    "width": width,
                    "height": height,
                    "fps": fps,
                    "duration": dur,
                    "html": txt,
                }
                qc_errs = cls.check_html_static_qc(txt, dur)
                if qc_errs and engine is not None:
                    spec = cls.repair_custom_html_with_llm(
                        scene=scene,
                        broken_html=txt,
                        errors=qc_errs,
                        style_id=style_id,
                        engine=engine,
                        width=width,
                        height=height,
                        fps=fps,
                    )
                return spec
        except Exception as e:
            print(f"[MotionGraphicsEngine] Custom HTML fallback for scene #{scene.scene_id}: {e}")
        return cls.build_motion_spec(scene, width=width, height=height, fps=fps)

    @staticmethod
    def check_html_static_qc(html: str, dur: float) -> List[str]:
        """Fast static QC on LLM-generated HTML/CSS/SVG before Playwright rendering."""
        errs: List[str] = []
        low = (html or "").lower()
        if "```" in html:
            errs.append("Remove stray markdown code fences (``` or ```html) from HTML.")
        if "requestanimationframe" in low or "setinterval" in low:
            errs.append("Remove requestAnimationFrame/setInterval; use pure CSS @keyframes so Playwright frame stepping works.")
        if re.search(r"<img\b|https?://", low):
            errs.append("Remove external URLs and <img> tags; use inline <svg> only.")
        for m in re.finditer(r"animation-delay\s*:\s*([0-9.]+)\s*s", low):
            try:
                if float(m.group(1)) > min(1.0, dur * 0.35):
                    errs.append(f"animation-delay ({m.group(1)}s) is too late; keep delays <= 0.6s so bars/cards finish animating early.")
                    break
            except ValueError:
                pass
        if "align-items" not in low or "justify-content" not in low:
            errs.append("Root container must center content with display:flex; align-items:center; justify-content:center; padding:56px 72px; box-sizing:border-box.")
        return errs

    @staticmethod
    def check_rendered_mp4_visual_qc(mp4_path: Path, dur: float) -> List[str]:
        """Extracts early & mid frames from rendered MP4 to catch blank screens, static clips, and off-center layouts."""
        errs: List[str] = []
        if not mp4_path.exists() or mp4_path.stat().st_size == 0:
            return ["Output MP4 is missing or empty."]
        try:
            import numpy as np
            from PIL import Image

            with tempfile.TemporaryDirectory(prefix="mot_qc_") as td:
                f1 = Path(td) / "f1.png"
                f2 = Path(td) / "f2.png"
                t1 = 0.2
                t2 = round(min(max(1.0, dur * 0.72), max(1.0, dur - 0.3)), 2)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t1), "-i", str(mp4_path), "-frames:v", "1", str(f1)], check=False)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t2), "-i", str(mp4_path), "-frames:v", "1", str(f2)], check=False)
                if not f2.exists():
                    return ["Failed to extract mid-clip frame from MP4."]
                a2 = np.asarray(Image.open(f2).resize((320, 180)).convert("RGB"), dtype=np.float32)
                center = a2[25:155, 45:275]
                if float(np.std(center)) < 10.0:
                    errs.append("Rendered mid-clip frame is blank/empty (elements stuck at opacity:0 or delayed too late). Make all primary cards/diagrams visible by 0.6s.")
                if f1.exists():
                    a1 = np.asarray(Image.open(f1).resize((320, 180)).convert("RGB"), dtype=np.float32)
                    if float(np.mean(np.abs(a2 - a1))) < 0.75:
                        errs.append("Clip has almost zero visible animation between 0.2s and mid-clip (looks like a static image). Add continuous animated bar fills, stroke-dashoffset paths, or rotating/moving elements.")
        except Exception:
            pass
        return errs

    @classmethod
    def repair_custom_html_with_llm(
        cls,
        scene: VisualScene,
        broken_html: str,
        errors: List[str],
        style_id: str = "",
        engine=None,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        language: str = "en",
    ) -> Dict[str, Any]:
        """Sends a detailed repair prompt with exact QC errors back to Groq/Gemini to fix broken HTML/SVG."""
        dur = max(1.5, float(scene.duration or 4.0))
        if engine is None:
            return cls.build_motion_spec(scene, width=width, height=height, fps=fps)
        err_bullets = "\n".join(f"- {e}" for e in errors)
        lang_keep = (
            ""
            if (language or "en").strip().lower().startswith("en")
            else f" Keep ALL visible on-screen text strictly in '{language}' (do not translate back to English)."
        )
        sys_p = (
            "You are a Senior Motion Graphics & SVG Repair Engineer. Fix the broken HTML/CSS/SVG animation below.\n"
            f"Target: {width}x{height}px, {dur:.2f}s, visual style '{style_id or 'century_old_photograph'}'.\n"
            f"Fix EVERY listed QC error. Keep content centered inside 56px 72px padding, visible from 0s–0.6s, animating smoothly across the clip, with NO markdown fences, NO subtitles, and complete matching labels on every branch/bar.{lang_keep}\n"
            "Output ONLY raw valid <!DOCTYPE html>...</html>."
        )
        usr_p = (
            f"Spoken Narration: {scene.narration_excerpt}\n"
            f"QC ERRORS TO FIX:\n{err_bullets}\n\n"
            f"BROKEN HTML:\n{broken_html[:7000]}"
        )
        try:
            raw = engine.generate_text(prompt=usr_p, system_prompt=sys_p, temperature=0.2, max_tokens=3600)
            txt = (raw or "").strip()
            html_m = re.search(r"(<!DOCTYPE html.*?</html>|<html.*?</html>)", txt, re.I | re.S)
            if html_m:
                txt = html_m.group(1).strip()
            txt = re.sub(r"```(?:html)?", "", txt, flags=re.I).strip()
            if "<html" in txt.lower() and ("<svg" in txt.lower() or "<div" in txt.lower()):
                return {"kind": "custom_html", "width": width, "height": height, "fps": fps, "duration": dur, "html": txt}
        except Exception as e:
            print(f"[MotionGraphicsEngine] Repair failed for scene #{scene.scene_id}: {e}")
        return {"kind": "custom_html", "width": width, "height": height, "fps": fps, "duration": dur, "html": broken_html}

    @classmethod
    def render_overlay_scenes(
        cls,
        scenes: List[VisualScene],
        overlays_dir: Path,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        force: bool = False,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> int:
        """Renders transparent VP9 alpha overlays (.webm) for scenes with motion overlay_specs."""
        ovl_scenes = [
            s for s in scenes
            if getattr(s, "overlay_specs", None)
            and any((ov.get("engine", "motion") != "stickadox") for ov in s.overlay_specs if isinstance(ov, dict))
        ]
        if not ovl_scenes or not cls.is_available():
            return 0

        overlays_dir.mkdir(parents=True, exist_ok=True)
        jobs: List[Dict[str, Any]] = []
        pending: Dict[str, tuple[VisualScene, Path, str]] = {}
        done = 0
        total = len(ovl_scenes)

        for sc in ovl_scenes:
            raw_ovl = next((ov for ov in sc.overlay_specs if isinstance(ov, dict) and ov.get("engine", "motion") != "stickadox"), {})
            base_spec = cls.build_motion_spec(sc, width=width, height=height, fps=fps)
            spec = {**base_spec, **raw_ovl, "width": width, "height": height, "fps": fps, "duration": max(1.5, float(sc.duration or 4.0)), "transparent": True}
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
                progress_callback(total, total, f"All {done} motion overlay(s) loaded from cache.")
            return done

    @classmethod
    def direct_custom_html_with_llm(
        cls,
        scene: VisualScene,
        story_context: str = "",
        style_id: str = "",
        engine=None,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        language: str = "en",
    ) -> Dict[str, Any]:
        """
        Sends narration, context, and visual style to Groq/Gemini and returns a
        self-contained {kind: 'custom_html', html: ...} spec rendered deterministically by Playwright.
        """
        dur = max(1.5, float(scene.duration or 4.0))
        if engine is None:
            return cls.build_motion_spec(scene, width=width, height=height, fps=fps)

        is_archival = "century_old" in (style_id or "").lower()
        palette_rule = (
            "BRIGHT LIGHT-GALLERY PARCHMENT PALETTE (matching ref-history documentary style): "
            "ALWAYS use a bright light-grey/cream gallery backdrop (#E6E0D4 -> #D8D1C4) with a crisp warm parchment card (#F6EEDC, soft drop shadow, thin sepia border #8C7A60), "
            "dark sepia ink (#23170D), archival crimson (#B93632) for highlights/circles/stamps, and muted brass (#9A6B2F). "
            "PREFER clean documentary card layouts matching the narration: CalendarPage (month/year header + day grid + red circle on date), NumberedList (1..4 crisp items with checkmarks), ParchmentLetter (wax seal + lines), ClockDial (elapsed time), or LedgerTable (debts/enemies). "
            "NEVER use dark black/brown full-screen backgrounds. Use Georgia / Courier New fonts."
            if is_archival
            else f"Match visual style '{style_id or 'editorial_documentary'}' with bright, high-contrast documentary colors."
        )
        system_prompt = (
            "You are a World-Class Documentary Motion Graphics & SVG Animation Designer (like Vox, Johnny Harris, and Stickadox).\n"
            f"Create a self-contained animated HTML5/CSS3/SVG scene at EXACTLY {width}x{height}px lasting {dur:.2f}s.\n"
            f"{palette_rule}\n\n"
            "STRICT TECHNICAL & DESIGN RULES:\n"
            "1. Output ONLY raw valid HTML starting with <!DOCTYPE html> and ending with </html> (no markdown fences, no commentary).\n"
            f"2. Root layout MUST center content inside a padded safe-area ({width}x{height}px, overflow: hidden, box-sizing: border-box, padding: 56px 72px, display: flex, align-items: center, justify-content: center). NEVER shove cards/charts to one side leaving half the screen empty, and NEVER clip text, papers, stamps, or gears off any screen edge.\n"
            "3. ZERO external URLs, ZERO Google Fonts links, ZERO <img> tags, ZERO fetch/network calls.\n"
            "4. ALL motion MUST use CSS @keyframes animations (with animation-fill-mode: forwards; timed within 0s to "
            f"{dur:.2f}s) so Playwright's document.getAnimations() scrubber can step every frame deterministically. Do NOT use setInterval/requestAnimationFrame.\n"
            "5. NEVER leave the screen blank/empty at t=0s or rely on late animation-delay (>0.6s) with opacity:0. Primary backdrop & container must be visible immediately, and secondary elements (bars filling, gears spinning, needles rising, seals stamping, paths drawing) must keep animating continuously across the clip so it never looks like a static image.\n"
            "6. NO SUBTITLES: NEVER render a bottom subtitle bar, lower-third transcript, or quote the full spoken sentence inside the HTML. Subtitles are handled separately. Only use crisp, large 1-5 word labels/headers (>= 24px body, >= 42px headers).\n"
            "7. MATHEMATICAL PRECISION: Any chart, bar, or gauge MUST have mathematically accurate widths/heights matching its axis ticks and printed number (e.g., if '$34,000' is shown on a '$0-$40,000' bar, the bar fill MUST be 85% and pass the $30,000 tick).\n"
            "8. Visually illustrate the EXACT spoken narration using clean, bold custom inline <svg> illustrations (silhouettes, gears, vaults, coins, balance scales, animated charts, stamped dossiers). Never draw ugly blob continents, generic padlocks, or 'ORIGIN -> TARGET' dots.\n"
            "9. STRICT GROUNDING: Only display numbers, names, and years ACTUALLY in the narration. NEVER write scene numbers ('SEC 101'), durations ('2.52s'), or invented dates.\n"
            + (
                ""
                if (language or "en").strip().lower().startswith("en")
                else f"10. LANGUAGE RULE (MANDATORY): Write ALL visible on-screen headings, labels, stamps, and chart text strictly in '{language}' (e.g., for German use natural German with proper ä, ö, ü, ß, and clean wrapping so longer words never clip).\n"
            )
        )
        user_prompt = (
            f"Duration: {dur:.2f}s ({width}x{height})\n"
            f"Story Context: {(story_context or '')[:350]}\n"
            f"Spoken Narration: {scene.narration_excerpt}\n"
            f"Visual Subject: {scene.visual_subject}\n"
            f"Visual Description: {scene.visual_description}\n"
            "Generate the complete <!DOCTYPE html>...</html> animation now."
        )
        try:
            raw = engine.generate_text(
                prompt=user_prompt,
                system_prompt=system_prompt,
                temperature=0.35,
                max_tokens=3600,
            )
            txt = (raw or "").strip()
            fence_m = re.search(r"```(?:html)?\s*(<!DOCTYPE html.*?</html>|<html.*?</html>)\s*```", txt, re.I | re.S)
            if fence_m:
                txt = fence_m.group(1).strip()
            else:
                html_m = re.search(r"(<!DOCTYPE html.*?</html>|<html.*?</html>)", txt, re.I | re.S)
                if html_m:
                    txt = html_m.group(1).strip()
            txt = re.sub(r"```(?:html)?", "", txt, flags=re.I).strip()
            if "<html" in txt.lower() and ("<svg" in txt.lower() or "<div" in txt.lower()):
                spec = {
                    "kind": "custom_html",
                    "width": width,
                    "height": height,
                    "fps": fps,
                    "duration": dur,
                    "html": txt,
                }
                qc_errs = cls.check_html_static_qc(txt, dur)
                if qc_errs and engine is not None:
                    spec = cls.repair_custom_html_with_llm(
                        scene=scene,
                        broken_html=txt,
                        errors=qc_errs,
                        style_id=style_id,
                        engine=engine,
                        width=width,
                        height=height,
                        fps=fps,
                    )
                return spec
        except Exception as e:
            print(f"[MotionGraphicsEngine] Custom HTML fallback for scene #{scene.scene_id}: {e}")
        return cls.build_motion_spec(scene, width=width, height=height, fps=fps)

    @staticmethod
    def check_html_static_qc(html: str, dur: float) -> List[str]:
        """Fast static QC on LLM-generated HTML/CSS/SVG before Playwright rendering."""
        errs: List[str] = []
        low = (html or "").lower()
        if "```" in html:
            errs.append("Remove stray markdown code fences (``` or ```html) from HTML.")
        if "requestanimationframe" in low or "setinterval" in low:
            errs.append("Remove requestAnimationFrame/setInterval; use pure CSS @keyframes so Playwright frame stepping works.")
        if re.search(r"<img\b|https?://", low):
            errs.append("Remove external URLs and <img> tags; use inline <svg> only.")
        for m in re.finditer(r"animation-delay\s*:\s*([0-9.]+)\s*s", low):
            try:
                if float(m.group(1)) > min(1.0, dur * 0.35):
                    errs.append(f"animation-delay ({m.group(1)}s) is too late; keep delays <= 0.6s so bars/cards finish animating early.")
                    break
            except ValueError:
                pass
        if "align-items" not in low or "justify-content" not in low:
            errs.append("Root container must center content with display:flex; align-items:center; justify-content:center; padding:56px 72px; box-sizing:border-box.")
        return errs

    @staticmethod
    def check_rendered_mp4_visual_qc(mp4_path: Path, dur: float) -> List[str]:
        """Extracts early & mid frames from rendered MP4 to catch blank screens, static clips, and off-center layouts."""
        errs: List[str] = []
        if not mp4_path.exists() or mp4_path.stat().st_size == 0:
            return ["Output MP4 is missing or empty."]
        try:
            import numpy as np
            from PIL import Image

            with tempfile.TemporaryDirectory(prefix="mot_qc_") as td:
                f1 = Path(td) / "f1.png"
                f2 = Path(td) / "f2.png"
                t1 = 0.2
                t2 = round(min(max(1.0, dur * 0.72), max(1.0, dur - 0.3)), 2)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t1), "-i", str(mp4_path), "-frames:v", "1", str(f1)], check=False)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t2), "-i", str(mp4_path), "-frames:v", "1", str(f2)], check=False)
                if not f2.exists():
                    return ["Failed to extract mid-clip frame from MP4."]
                a2 = np.asarray(Image.open(f2).resize((320, 180)).convert("RGB"), dtype=np.float32)
                center = a2[25:155, 45:275]
                if float(np.std(center)) < 10.0:
                    errs.append("Rendered mid-clip frame is blank/empty (elements stuck at opacity:0 or delayed too late). Make all primary cards/diagrams visible by 0.6s.")
                if f1.exists():
                    a1 = np.asarray(Image.open(f1).resize((320, 180)).convert("RGB"), dtype=np.float32)
                    if float(np.mean(np.abs(a2 - a1))) < 0.75:
                        errs.append("Clip has almost zero visible animation between 0.2s and mid-clip (looks like a static image). Add continuous animated bar fills, stroke-dashoffset paths, or rotating/moving elements.")
        except Exception:
            pass
        return errs

    @classmethod
    def repair_custom_html_with_llm(
        cls,
        scene: VisualScene,
        broken_html: str,
        errors: List[str],
        style_id: str = "",
        engine=None,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        language: str = "en",
    ) -> Dict[str, Any]:
        """Sends a detailed repair prompt with exact QC errors back to Groq/Gemini to fix broken HTML/SVG."""
        dur = max(1.5, float(scene.duration or 4.0))
        if engine is None:
            return cls.build_motion_spec(scene, width=width, height=height, fps=fps)
        err_bullets = "\n".join(f"- {e}" for e in errors)
        lang_keep = (
            ""
            if (language or "en").strip().lower().startswith("en")
            else f" Keep ALL visible on-screen text strictly in '{language}' (do not translate back to English)."
        )
        sys_p = (
            "You are a Senior Motion Graphics & SVG Repair Engineer. Fix the broken HTML/CSS/SVG animation below.\n"
            f"Target: {width}x{height}px, {dur:.2f}s, visual style '{style_id or 'century_old_photograph'}'.\n"
            f"Fix EVERY listed QC error. Keep content centered inside 56px 72px padding, visible from 0s–0.6s, animating smoothly across the clip, with NO markdown fences, NO subtitles, and complete matching labels on every branch/bar.{lang_keep}\n"
            "Output ONLY raw valid <!DOCTYPE html>...</html>."
        )
        usr_p = (
            f"Spoken Narration: {scene.narration_excerpt}\n"
            f"QC ERRORS TO FIX:\n{err_bullets}\n\n"
            f"BROKEN HTML:\n{broken_html[:7000]}"
        )
        try:
            raw = engine.generate_text(prompt=usr_p, system_prompt=sys_p, temperature=0.2, max_tokens=3600)
            txt = (raw or "").strip()
            html_m = re.search(r"(<!DOCTYPE html.*?</html>|<html.*?</html>)", txt, re.I | re.S)
            if html_m:
                txt = html_m.group(1).strip()
            txt = re.sub(r"```(?:html)?", "", txt, flags=re.I).strip()
            if "<html" in txt.lower() and ("<svg" in txt.lower() or "<div" in txt.lower()):
                return {"kind": "custom_html", "width": width, "height": height, "fps": fps, "duration": dur, "html": txt}
        except Exception as e:
            print(f"[MotionGraphicsEngine] Repair failed for scene #{scene.scene_id}: {e}")
        return {"kind": "custom_html", "width": width, "height": height, "fps": fps, "duration": dur, "html": broken_html}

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
                        sc_obj.overlay_video_path = evt["path"]
                        h_file.write_text(digest, encoding="utf-8")
                        done += 1
                        if progress_callback:
                            progress_callback(done, total, f"Rendered alpha overlay {done}/{total} (Scene #{sid})")
                except json.JSONDecodeError:
                    log_lines.append(line)
                    if len(log_lines) > 20:
                        log_lines.pop(0)
            ret = proc.wait(timeout=max(300, len(jobs) * 120))
            if ret != 0:
                tail = " | ".join(log_lines[-5:])
                raise RuntimeError(f"Motion overlay render exited with code {ret}" + (f": {tail}" if tail else ""))
        finally:
            manifest_path.unlink(missing_ok=True)

        return done

    @classmethod
    def direct_custom_html_with_llm(
        cls,
        scene: VisualScene,
        story_context: str = "",
        style_id: str = "",
        engine=None,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        language: str = "en",
    ) -> Dict[str, Any]:
        """
        Sends narration, context, and visual style to Groq/Gemini and returns a
        self-contained {kind: 'custom_html', html: ...} spec rendered deterministically by Playwright.
        """
        dur = max(1.5, float(scene.duration or 4.0))
        if engine is None:
            return cls.build_motion_spec(scene, width=width, height=height, fps=fps)

        is_archival = "century_old" in (style_id or "").lower()
        palette_rule = (
            "BRIGHT LIGHT-GALLERY PARCHMENT PALETTE (matching ref-history documentary style): "
            "ALWAYS use a bright light-grey/cream gallery backdrop (#E6E0D4 -> #D8D1C4) with a crisp warm parchment card (#F6EEDC, soft drop shadow, thin sepia border #8C7A60), "
            "dark sepia ink (#23170D), archival crimson (#B93632) for highlights/circles/stamps, and muted brass (#9A6B2F). "
            "PREFER clean documentary card layouts matching the narration: CalendarPage (month/year header + day grid + red circle on date), NumberedList (1..4 crisp items with checkmarks), ParchmentLetter (wax seal + lines), ClockDial (elapsed time), or LedgerTable (debts/enemies). "
            "NEVER use dark black/brown full-screen backgrounds. Use Georgia / Courier New fonts."
            if is_archival
            else f"Match visual style '{style_id or 'editorial_documentary'}' with bright, high-contrast documentary colors."
        )
        system_prompt = (
            "You are a World-Class Documentary Motion Graphics & SVG Animation Designer (like Vox, Johnny Harris, and Stickadox).\n"
            f"Create a self-contained animated HTML5/CSS3/SVG scene at EXACTLY {width}x{height}px lasting {dur:.2f}s.\n"
            f"{palette_rule}\n\n"
            "STRICT TECHNICAL & DESIGN RULES:\n"
            "1. Output ONLY raw valid HTML starting with <!DOCTYPE html> and ending with </html> (no markdown fences, no commentary).\n"
            f"2. Root layout MUST center content inside a padded safe-area ({width}x{height}px, overflow: hidden, box-sizing: border-box, padding: 56px 72px, display: flex, align-items: center, justify-content: center). NEVER shove cards/charts to one side leaving half the screen empty, and NEVER clip text, papers, stamps, or gears off any screen edge.\n"
            "3. ZERO external URLs, ZERO Google Fonts links, ZERO <img> tags, ZERO fetch/network calls.\n"
            "4. ALL motion MUST use CSS @keyframes animations (with animation-fill-mode: forwards; timed within 0s to "
            f"{dur:.2f}s) so Playwright's document.getAnimations() scrubber can step every frame deterministically. Do NOT use setInterval/requestAnimationFrame.\n"
            "5. NEVER leave the screen blank/empty at t=0s or rely on late animation-delay (>0.6s) with opacity:0. Primary backdrop & container must be visible immediately, and secondary elements (bars filling, gears spinning, needles rising, seals stamping, paths drawing) must keep animating continuously across the clip so it never looks like a static image.\n"
            "6. NO SUBTITLES: NEVER render a bottom subtitle bar, lower-third transcript, or quote the full spoken sentence inside the HTML. Subtitles are handled separately. Only use crisp, large 1-5 word labels/headers (>= 24px body, >= 42px headers).\n"
            "7. MATHEMATICAL PRECISION: Any chart, bar, or gauge MUST have mathematically accurate widths/heights matching its axis ticks and printed number (e.g., if '$34,000' is shown on a '$0-$40,000' bar, the bar fill MUST be 85% and pass the $30,000 tick).\n"
            "8. Visually illustrate the EXACT spoken narration using clean, bold custom inline <svg> illustrations (silhouettes, gears, vaults, coins, balance scales, animated charts, stamped dossiers). Never draw ugly blob continents, generic padlocks, or 'ORIGIN -> TARGET' dots.\n"
            "9. STRICT GROUNDING: Only display numbers, names, and years ACTUALLY in the narration. NEVER write scene numbers ('SEC 101'), durations ('2.52s'), or invented dates.\n"
            + (
                ""
                if (language or "en").strip().lower().startswith("en")
                else f"10. LANGUAGE RULE (MANDATORY): Write ALL visible on-screen headings, labels, stamps, and chart text strictly in '{language}' (e.g., for German use natural German with proper ä, ö, ü, ß, and clean wrapping so longer words never clip).\n"
            )
        )
        user_prompt = (
            f"Duration: {dur:.2f}s ({width}x{height})\n"
            f"Story Context: {(story_context or '')[:350]}\n"
            f"Spoken Narration: {scene.narration_excerpt}\n"
            f"Visual Subject: {scene.visual_subject}\n"
            f"Visual Description: {scene.visual_description}\n"
            "Generate the complete <!DOCTYPE html>...</html> animation now."
        )
        try:
            raw = engine.generate_text(
                prompt=user_prompt,
                system_prompt=system_prompt,
                temperature=0.35,
                max_tokens=3600,
            )
            txt = (raw or "").strip()
            fence_m = re.search(r"```(?:html)?\s*(<!DOCTYPE html.*?</html>|<html.*?</html>)\s*```", txt, re.I | re.S)
            if fence_m:
                txt = fence_m.group(1).strip()
            else:
                html_m = re.search(r"(<!DOCTYPE html.*?</html>|<html.*?</html>)", txt, re.I | re.S)
                if html_m:
                    txt = html_m.group(1).strip()
            txt = re.sub(r"```(?:html)?", "", txt, flags=re.I).strip()
            if "<html" in txt.lower() and ("<svg" in txt.lower() or "<div" in txt.lower()):
                spec = {
                    "kind": "custom_html",
                    "width": width,
                    "height": height,
                    "fps": fps,
                    "duration": dur,
                    "html": txt,
                }
                qc_errs = cls.check_html_static_qc(txt, dur)
                if qc_errs and engine is not None:
                    spec = cls.repair_custom_html_with_llm(
                        scene=scene,
                        broken_html=txt,
                        errors=qc_errs,
                        style_id=style_id,
                        engine=engine,
                        width=width,
                        height=height,
                        fps=fps,
                    )
                return spec
        except Exception as e:
            print(f"[MotionGraphicsEngine] Custom HTML fallback for scene #{scene.scene_id}: {e}")
        return cls.build_motion_spec(scene, width=width, height=height, fps=fps)

    @staticmethod
    def check_html_static_qc(html: str, dur: float) -> List[str]:
        """Fast static QC on LLM-generated HTML/CSS/SVG before Playwright rendering."""
        errs: List[str] = []
        low = (html or "").lower()
        if "```" in html:
            errs.append("Remove stray markdown code fences (``` or ```html) from HTML.")
        if "requestanimationframe" in low or "setinterval" in low:
            errs.append("Remove requestAnimationFrame/setInterval; use pure CSS @keyframes so Playwright frame stepping works.")
        if re.search(r"<img\b|https?://", low):
            errs.append("Remove external URLs and <img> tags; use inline <svg> only.")
        for m in re.finditer(r"animation-delay\s*:\s*([0-9.]+)\s*s", low):
            try:
                if float(m.group(1)) > min(1.0, dur * 0.35):
                    errs.append(f"animation-delay ({m.group(1)}s) is too late; keep delays <= 0.6s so bars/cards finish animating early.")
                    break
            except ValueError:
                pass
        if "align-items" not in low or "justify-content" not in low:
            errs.append("Root container must center content with display:flex; align-items:center; justify-content:center; padding:56px 72px; box-sizing:border-box.")
        return errs

    @staticmethod
    def check_rendered_mp4_visual_qc(mp4_path: Path, dur: float) -> List[str]:
        """Extracts early & mid frames from rendered MP4 to catch blank screens, static clips, and off-center layouts."""
        errs: List[str] = []
        if not mp4_path.exists() or mp4_path.stat().st_size == 0:
            return ["Output MP4 is missing or empty."]
        try:
            import numpy as np
            from PIL import Image

            with tempfile.TemporaryDirectory(prefix="mot_qc_") as td:
                f1 = Path(td) / "f1.png"
                f2 = Path(td) / "f2.png"
                t1 = 0.2
                t2 = round(min(max(1.0, dur * 0.72), max(1.0, dur - 0.3)), 2)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t1), "-i", str(mp4_path), "-frames:v", "1", str(f1)], check=False)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t2), "-i", str(mp4_path), "-frames:v", "1", str(f2)], check=False)
                if not f2.exists():
                    return ["Failed to extract mid-clip frame from MP4."]
                a2 = np.asarray(Image.open(f2).resize((320, 180)).convert("RGB"), dtype=np.float32)
                center = a2[25:155, 45:275]
                if float(np.std(center)) < 10.0:
                    errs.append("Rendered mid-clip frame is blank/empty (elements stuck at opacity:0 or delayed too late). Make all primary cards/diagrams visible by 0.6s.")
                if f1.exists():
                    a1 = np.asarray(Image.open(f1).resize((320, 180)).convert("RGB"), dtype=np.float32)
                    if float(np.mean(np.abs(a2 - a1))) < 0.75:
                        errs.append("Clip has almost zero visible animation between 0.2s and mid-clip (looks like a static image). Add continuous animated bar fills, stroke-dashoffset paths, or rotating/moving elements.")
        except Exception:
            pass
        return errs

    @classmethod
    def repair_custom_html_with_llm(
        cls,
        scene: VisualScene,
        broken_html: str,
        errors: List[str],
        style_id: str = "",
        engine=None,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        language: str = "en",
    ) -> Dict[str, Any]:
        """Sends a detailed repair prompt with exact QC errors back to Groq/Gemini to fix broken HTML/SVG."""
        dur = max(1.5, float(scene.duration or 4.0))
        if engine is None:
            return cls.build_motion_spec(scene, width=width, height=height, fps=fps)
        err_bullets = "\n".join(f"- {e}" for e in errors)
        lang_keep = (
            ""
            if (language or "en").strip().lower().startswith("en")
            else f" Keep ALL visible on-screen text strictly in '{language}' (do not translate back to English)."
        )
        sys_p = (
            "You are a Senior Motion Graphics & SVG Repair Engineer. Fix the broken HTML/CSS/SVG animation below.\n"
            f"Target: {width}x{height}px, {dur:.2f}s, visual style '{style_id or 'century_old_photograph'}'.\n"
            f"Fix EVERY listed QC error. Keep content centered inside 56px 72px padding, visible from 0s–0.6s, animating smoothly across the clip, with NO markdown fences, NO subtitles, and complete matching labels on every branch/bar.{lang_keep}\n"
            "Output ONLY raw valid <!DOCTYPE html>...</html>."
        )
        usr_p = (
            f"Spoken Narration: {scene.narration_excerpt}\n"
            f"QC ERRORS TO FIX:\n{err_bullets}\n\n"
            f"BROKEN HTML:\n{broken_html[:7000]}"
        )
        try:
            raw = engine.generate_text(prompt=usr_p, system_prompt=sys_p, temperature=0.2, max_tokens=3600)
            txt = (raw or "").strip()
            html_m = re.search(r"(<!DOCTYPE html.*?</html>|<html.*?</html>)", txt, re.I | re.S)
            if html_m:
                txt = html_m.group(1).strip()
            txt = re.sub(r"```(?:html)?", "", txt, flags=re.I).strip()
            if "<html" in txt.lower() and ("<svg" in txt.lower() or "<div" in txt.lower()):
                return {"kind": "custom_html", "width": width, "height": height, "fps": fps, "duration": dur, "html": txt}
        except Exception as e:
            print(f"[MotionGraphicsEngine] Repair failed for scene #{scene.scene_id}: {e}")
        return {"kind": "custom_html", "width": width, "height": height, "fps": fps, "duration": dur, "html": broken_html}

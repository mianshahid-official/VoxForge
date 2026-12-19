"""
High-performance FFmpeg Video Rendering Engine.
Compiles storyboard scenes, image assets, Ken Burns camera motion,
voiceover audio, and dynamic karaoke subtitles into upload-ready MP4 videos.
"""
import os
import re
import subprocess
import shutil
import tempfile
from pathlib import Path
from typing import List, Optional, Callable, Dict, Any, Tuple
from PIL import Image, ImageDraw, ImageFont

try:
    from PySide6.QtCore import QThread, Signal, QObject
except (ImportError, ModuleNotFoundError):
    class QObject:
        def __init__(self, parent=None): pass
    class QThread:
        def __init__(self, parent=None): pass
        def start(self): pass
        def isRunning(self): return False
        def terminate(self): pass
        def wait(self): pass
    class Signal:
        def __init__(self, *args): pass
        def emit(self, *args): pass
        def connect(self, *args): pass

from app.models.scene import VisualScene
from app.models.timeline import NarrationData
from app.models.video_config import (
    VideoRenderSettings,
    AspectRatio,
    MotionPreset,
    VideoOverlay,
    SubtitlePreset,
    TransitionStyle
)
from app.core.subtitle_engine import SubtitleEngine


def escape_ffmpeg_filter_path(path_str: str) -> str:
    r"""
    Escapes a file path for FFmpeg filtergraph strings on Windows and Unix.
    Colons and backslashes need escaping: 'D:\path\sub.ass' -> 'D\:/path/sub.ass'
    """
    p = str(Path(path_str).resolve()).replace("\\", "/")
    # Escape colon after drive letter e.g. D: -> D\:
    if len(p) >= 2 and p[1] == ":":
        p = p[0] + "\\:" + p[2:]
    # Escape single quotes and brackets if any
    p = p.replace("'", "\\'").replace("[", "\\[").replace("]", "\\]")
    return p


class VideoRenderer:
    """Core video rendering engine using FFmpeg."""

    @staticmethod
    def is_ffmpeg_available() -> bool:
        """Checks if ffmpeg is accessible on system PATH."""
        return shutil.which("ffmpeg") is not None

    @classmethod
    def create_placeholder_image(
        cls,
        output_path: str,
        scene_num: int,
        scene_title: str,
        width: int = 1920,
        height: int = 1080
    ) -> str:
        """Creates a professional placeholder image if an image asset is missing for a scene."""
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)

        # Gradient dark slate background
        img = Image.new("RGB", (width, height), color=(18, 24, 38))
        draw = ImageDraw.Draw(img)

        # Subtle grid / box decoration
        margin = int(width * 0.05)
        draw.rectangle(
            [margin, margin, width - margin, height - margin],
            outline=(45, 55, 75),
            width=3
        )

        header_text = f"SCENE {scene_num:02d}"
        body_text = scene_title if len(scene_title) < 60 else (scene_title[:57] + "...")

        # Draw text
        try:
            font_lg = ImageFont.truetype("arial.ttf", int(height * 0.06))
            font_sm = ImageFont.truetype("arial.ttf", int(height * 0.035))
        except Exception:
            font_lg = ImageFont.load_default()
            font_sm = ImageFont.load_default()

        draw.text((width // 2, height // 2 - 40), header_text, fill=(0, 210, 255), anchor="mm", font=font_lg)
        draw.text((width // 2, height // 2 + 30), body_text, fill=(200, 210, 225), anchor="mm", font=font_sm)

        img.save(out_p, "JPEG", quality=90)
        return str(out_p.resolve())

    @classmethod
    def build_zoompan_filter(
        cls,
        motion: MotionPreset,
        scene_index: int,
        duration_sec: float,
        fps: int,
        target_w: int,
        target_h: int,
        zoom_factor: float = 1.15
    ) -> str:
        """
        Builds the FFmpeg filter for shake-free static video or soft, smooth Ken Burns camera motion.
        """
        dur_frames = max(1, int(round(duration_sec * fps)))

        eff_motion = motion
        if motion == MotionPreset.SUBTLE_ALTERNATING:
            eff_motion = MotionPreset.ZOOM_IN if (scene_index % 2 == 0) else MotionPreset.ZOOM_OUT

        # Clean, 100% shake-free static video (preserves authentic torn/worn paper edges)
        if eff_motion == MotionPreset.STATIC or eff_motion is None:
            return (
                f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,"
                f"setsar=1,fps={fps},trim=duration={duration_sec:.3f},setpts=PTS-STARTPTS"
            )

        # Smooth Ken Burns (with trunc rounding to eliminate FFmpeg integer pixel wobble/jitter)
        zoom_range = max(0.04, zoom_factor - 1.0)
        step = zoom_range / max(1, dur_frames)

        if eff_motion == MotionPreset.ZOOM_IN:
            z_expr = f"min(zoom+{step:.5f},{zoom_factor:.3f})"
            x_expr = "trunc(iw/2-(iw/zoom/2))"
            y_expr = "trunc(ih/2-(ih/zoom/2))"
        elif eff_motion == MotionPreset.ZOOM_OUT:
            z_expr = f"if(lte(zoom,1.0),{zoom_factor:.3f},max(1.0,zoom-{step:.5f}))"
            x_expr = "trunc(iw/2-(iw/zoom/2))"
            y_expr = "trunc(ih/2-(ih/zoom/2))"
        elif eff_motion == MotionPreset.PAN_LEFT_RIGHT:
            pan_speed = (target_w * 0.06) / max(1, dur_frames)
            z_expr = "1.08"
            x_expr = f"if(lte(on,1),0,min(iw-iw/zoom,x+{pan_speed:.3f}))"
            y_expr = "trunc(ih/2-(ih/zoom/2))"
        elif eff_motion == MotionPreset.PAN_RIGHT_LEFT:
            pan_speed = (target_w * 0.06) / max(1, dur_frames)
            z_expr = "1.08"
            x_expr = f"if(lte(on,1),iw-iw/zoom,max(0,x-{pan_speed:.3f}))"
            y_expr = "trunc(ih/2-(ih/zoom/2))"
        else:
            return (
                f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,"
                f"setsar=1,fps={fps},trim=duration={duration_sec:.3f},setpts=PTS-STARTPTS"
            )

        return (
            f"scale={target_w*2}:{target_h*2}:force_original_aspect_ratio=increase,"
            f"crop={target_w*2}:{target_h*2},"
            f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={dur_frames}:s={target_w}x{target_h}:fps={fps},"
            f"trim=duration={duration_sec:.3f},setpts=PTS-STARTPTS"
        )

    @classmethod
    def validate_assets_for_rendering(
        cls,
        scenes: List[VisualScene],
        audio_path: Optional[str] = None,
        allow_placeholders: bool = False,
    ) -> Dict[str, Any]:
        """
        QC gate executed before every render path.
        Rejects missing or placeholder assets loudly unless explicitly overridden.
        """
        errors: List[str] = []
        warnings: List[str] = []
        missing_scene_ids: List[str] = []

        if not audio_path or not Path(audio_path).exists():
            errors.append(f"Audio file missing or not found: {audio_path}")
        if not scenes:
            errors.append("Storyboard contains zero scenes.")

        for sc in scenes:
            vid_p = getattr(sc, "rendered_video_path", None) or getattr(sc, "map_video_path", None) or getattr(sc, "motion_video_path", None)
            has_vid = bool(vid_p) and Path(vid_p).exists()
            img_p = getattr(sc, "image_path", None)
            has_img = bool(img_p) and Path(img_p).exists()
            is_placeholder = bool(img_p) and "placeholder" in Path(img_p).name.lower()

            if has_vid:
                continue
            if has_img and not is_placeholder:
                continue
            missing_scene_ids.append(sc.scene_id)

        if missing_scene_ids:
            msg = (
                f"Render blocked by Placeholder QC Gate: {len(missing_scene_ids)} scene(s) have "
                f"missing or placeholder assets: {', '.join(missing_scene_ids)}"
            )
            if allow_placeholders:
                warnings.append(f"{msg} (Overridden by allow_placeholders=True).")
            else:
                errors.append(msg)

        return {
            "is_valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "missing_count": len(missing_scene_ids),
            "missing_scene_ids": missing_scene_ids,
        }

    @classmethod
    def render_video(
        cls,
        scenes: List[VisualScene],
        audio_path: str,
        output_video_path: str,
        settings: Optional[VideoRenderSettings] = None,
        narration: Optional[NarrationData] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None
    ) -> str:
        return cls.render_video_sync(
            scenes=scenes,
            audio_path=audio_path,
            output_video_path=output_video_path,
            settings=settings,
            narration=narration,
            progress_callback=progress_callback
        )

    @classmethod
    def render_video_sync(
        cls,
        scenes: List[VisualScene],
        audio_path: str,
        output_video_path: str,
        settings: Optional[VideoRenderSettings] = None,
        narration: Optional[NarrationData] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None
    ) -> str:
        """
        Compiles scenes, images, Ken Burns motion, voiceover, and subtitles into MP4.
        """
        if not cls.is_ffmpeg_available():
            raise RuntimeError("FFmpeg is not installed or not found on system PATH.")

        if not scenes:
            raise ValueError("No scenes provided for video rendering.")

        audio_p = Path(audio_path)
        if not audio_p.exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")

        cfg = settings or VideoRenderSettings()
        allow_ph = bool(getattr(cfg, "allow_placeholders", False))
        qc = cls.validate_assets_for_rendering(scenes, audio_path=audio_path, allow_placeholders=allow_ph)
        if not qc["is_valid"]:
            raise RuntimeError(" | ".join(qc["errors"]))
        
        # Robust aspect ratio resolution (handles enum, string, or tuple)
        ar = getattr(cfg, "aspect_ratio", AspectRatio.LANDSCAPE_16_9)
        if isinstance(ar, str):
            if "9:16" in ar or "vertical" in ar.lower():
                target_w, target_h = (1080, 1920)
            elif "1:1" in ar or "square" in ar.lower():
                target_w, target_h = (1080, 1080)
            else:
                target_w, target_h = (1920, 1080)
        elif hasattr(ar, "dimensions"):
            target_w, target_h = ar.dimensions
        elif isinstance(ar, (list, tuple)) and len(ar) >= 2:
            target_w, target_h = (int(ar[0]), int(ar[1]))
        else:
            target_w, target_h = (1920, 1080)

        fps = cfg.fps
        out_p = Path(output_video_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)

        temp_dir = Path(tempfile.mkdtemp(prefix="promptbeast_render_"))

        try:
            if progress_callback:
                progress_callback(5.0, "Preparing scene visual assets...")

            # 1. Resolve visual assets (map/stickadox/motion video MP4 or image path) for all scenes
            prepared_assets: List[Tuple[str, str]] = []
            for i, sc in enumerate(scenes):
                vid_p = getattr(sc, "rendered_video_path", None) or getattr(sc, "map_video_path", None) or getattr(sc, "motion_video_path", None)
                if vid_p and Path(vid_p).exists():
                    prepared_assets.append(("video", vid_p))
                elif sc.image_path and Path(sc.image_path).exists():
                    prepared_assets.append(("image", sc.image_path))
                else:
                    placeholder_file = str(temp_dir / f"placeholder_{i+1:03d}.jpg")
                    cls.create_placeholder_image(
                        placeholder_file,
                        scene_num=i + 1,
                        scene_title=getattr(sc, "visual_summary", None) or getattr(sc, "visual_subject", sc.scene_id),
                        width=target_w,
                        height=target_h
                    )
                    prepared_assets.append(("image", placeholder_file))

            # 2. Memory-Safe Segmented Rendering (Immune to Out-Of-Memory and Windows CMD length limits)
            # Phase 1: Encode motion segments scene-by-scene (O(1) memory per scene)
            from app.core.doc_effects import (
                build_foley_wav,
                build_photo_pile_image,
                create_stamp_or_lower_third_png,
                detect_stamp_cue,
                is_slider_wipe_scene,
            )

            seg_files: List[Path] = []
            foley_events: List[Tuple[float, str]] = []
            total_scenes = len(scenes)

            import random
            rng = random.Random(1337)
            trans_mode = getattr(cfg, "transition_style", TransitionStyle.RANDOM)
            prev_end_frame = 0
            recent_still_paths: List[str] = []

            narrator_ovl = getattr(cfg, "narrator_overlay_path", None)
            has_narrator_ovl = bool(narrator_ovl and Path(narrator_ovl).is_file())
            narrator_w = max(180, int(round(target_w * 0.26)))
            seg_tasks = []

            for i, (sc, (asset_kind, asset_path)) in enumerate(zip(scenes, prepared_assets)):
                start_sec = prev_end_frame / float(fps)
                end_frame = max(prev_end_frame + 1, int(round(sc.end * fps))) if sc.end > 0 else (prev_end_frame + max(1, int(round(max(0.5, sc.duration) * fps))))
                n_frames = max(1, end_frame - prev_end_frame)
                exact_dur = n_frames / float(fps)
                prev_end_frame = end_frame
                prev_kind = prepared_assets[i - 1][0] if i > 0 else None
                prev_path = prepared_assets[i - 1][1] if i > 0 else None

                eff_asset_path = asset_path
                if asset_kind == "image":
                    recent_still_paths.append(asset_path)
                    # #8 Photo Pile: 3+ consecutive short still images (<= 2.6s)
                    if len(recent_still_paths) >= 3 and exact_dur <= 2.6 and sc.duration <= 2.6:
                        pile_p = temp_dir / f"pile_{i:04d}.jpg"
                        build_photo_pile_image(recent_still_paths, pile_p, target_w, target_h, seed=i + 10)
                        eff_asset_path = str(pile_p)
                        foley_events.append((start_sec, "shutter"))
                else:
                    recent_still_paths.clear()
                    foley_events.append((start_sec, "parchment"))
                    stk_spec = getattr(sc, "stickadox_spec", None) or {}
                    for ev in stk_spec.get("sfxEvents") or []:
                        if isinstance(ev, dict) and ev.get("preset"):
                            foley_events.append((start_sec + float(ev.get("time", 0.2)), str(ev["preset"])))

                use_slider = (
                    asset_kind == "image"
                    and prev_path is not None
                    and is_slider_wipe_scene(sc, prev_kind, exact_dur)
                )

                if asset_kind == "image" and getattr(sc, "is_framed_archival", False):
                    try:
                        from PIL import Image, ImageDraw, ImageFilter, ImageFont
                        dshot = getattr(sc, "director_shot", None)
                        cap = (getattr(dshot, "frame_caption", "") if dshot else "") or (sc.visual_subject or "")[:40]
                        sub = (getattr(dshot, "frame_subtitle", "") if dshot else "") or ""
                        mood = (getattr(dshot, "lighting_mood", "bright_gallery") if dshot else "bright_gallery") or "bright_gallery"
                        layout = (getattr(dshot, "frame_layout", "single") if dshot else "single") or "single"
                        bullets = list(getattr(dshot, "bullets", []) or []) if dshot else []
                        sec_img = (getattr(dshot, "secondary_image_path", None) if dshot else None) or prev_path
                        cap = cap.replace("→", "TO").replace("—", "-").upper()
                        sub = sub.replace("→", "TO").replace("—", "-").upper()

                        if mood == "dark_candlelight":
                            base_rgb, cap_col, sub_col = (28, 22, 18), (242, 226, 188), (214, 182, 120)
                        elif mood == "warm_interior":
                            base_rgb, cap_col, sub_col = (118, 90, 62), (250, 242, 224), (228, 212, 180)
                        else:
                            base_rgb, cap_col, sub_col = (226, 221, 211), (43, 37, 32), (88, 76, 62)

                        bg = Image.new("RGB", (target_w, target_h), base_rgb)
                        draw = ImageDraw.Draw(bg)
                        for yy in range(0, target_h, 4):
                            delta = int(abs(yy - target_h // 2) * 0.03)
                            draw.line([(0, yy), (target_w, yy)], fill=(max(0, base_rgb[0] - delta), max(0, base_rgb[1] - delta), max(0, base_rgb[2] - delta)), width=4)

                        def _paste_framed(canvas_img, img_file, box):
                            bx0, by0, bx1, by1 = box
                            sh_l = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
                            ImageDraw.Draw(sh_l).rectangle([(bx0 - 8, by0 - 6), (bx1 + 12, by1 + 14)], fill=(20, 16, 12, 85))
                            sh_l = sh_l.filter(ImageFilter.GaussianBlur(12))
                            out_c = Image.alpha_composite(canvas_img.convert("RGBA"), sh_l).convert("RGB")
                            ImageDraw.Draw(out_c).rectangle([(bx0 - 9, by0 - 9), (bx1 + 9, by1 + 9)], fill=(250, 247, 240), outline=(140, 128, 108), width=3)
                            im = Image.open(img_file).convert("RGB")
                            fw, fh = bx1 - bx0, by1 - by0
                            ir, fr = im.width / max(1, im.height), fw / max(1, fh)
                            nw, nh = (int(fh * ir), fh) if ir > fr else (fw, int(fw / max(0.01, ir)))
                            im = im.resize((nw, nh), Image.Resampling.LANCZOS)
                            cx, cy = (nw - fw) // 2, (nh - fh) // 2
                            out_c.paste(im.crop((cx, cy, cx + fw, cy + fh)), (bx0, by0))
                            return out_c

                        try:
                            f_cap = ImageFont.truetype("C:/Windows/Fonts/georgiab.ttf", max(20, int(target_h * 0.042)))
                            f_sub = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", max(14, int(target_h * 0.024)))
                            f_bul = ImageFont.truetype("C:/Windows/Fonts/georgiab.ttf", max(18, int(target_h * 0.032)))
                        except Exception:
                            f_cap = ImageFont.load_default()
                            f_sub = ImageFont.load_default()
                            f_bul = ImageFont.load_default()

                        if layout == "dual_comparison" and sec_img and Path(sec_img).exists():
                            bg = _paste_framed(bg, eff_asset_path, (int(target_w * 0.16), int(target_h * 0.15), int(target_w * 0.48), int(target_h * 0.74)))
                            bg = _paste_framed(bg, sec_img, (int(target_w * 0.52), int(target_h * 0.15), int(target_w * 0.84), int(target_h * 0.74)))
                            draw = ImageDraw.Draw(bg)
                        elif layout == "single_with_bullets" and bullets:
                            bg = _paste_framed(bg, eff_asset_path, (int(target_w * 0.20), int(target_h * 0.14), int(target_w * 0.60), int(target_h * 0.75)))
                            draw = ImageDraw.Draw(bg)
                            bx = int(target_w * 0.64)
                            for bi, btxt in enumerate(bullets[:3]):
                                by = int(target_h * (0.28 + bi * 0.14))
                                draw.text((bx, by), f"* {btxt.replace('→', 'TO')[:28]}", fill=cap_col, font=f_bul, anchor="lm")
                        else:
                            bg = _paste_framed(bg, eff_asset_path, (int(target_w * 0.23), int(target_h * 0.12), int(target_w * 0.77), int(target_h * 0.75)))
                            draw = ImageDraw.Draw(bg)

                        if cap:
                            draw.text((target_w // 2, int(target_h * 0.065)), cap, fill=cap_col, font=f_cap, anchor="mm")
                        if sub:
                            draw.text((target_w // 2, int(target_h * 0.825)), sub, fill=sub_col, font=f_sub, anchor="mm")
                        framed_png = temp_dir / f"framed_{i:04d}.png"
                        bg.save(framed_png)
                        eff_asset_path = str(framed_png)
                    except Exception as _frm_err:
                        print(f"[VideoRenderer] framed_archival render warning: {_frm_err}")

                if asset_kind == "video":
                    base_filter = (
                        f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                        f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,"
                        f"format=yuv420p,setsar=1,fps={fps},"
                        f"tpad=stop_mode=clone:stop_duration={exact_dur:.6f},"
                        f"trim=duration={exact_dur:.6f},setpts=PTS-STARTPTS"
                    )
                else:
                    is_century_old = "century_old" in str(getattr(cfg, "style_id", "") or "").lower()
                    scene_motion_raw = str(getattr(sc, "camera_motion", "") or "").strip().lower()
                    motion_map = {
                        "static": MotionPreset.STATIC,
                        "zoom_in": MotionPreset.ZOOM_IN,
                        "zoom_out": MotionPreset.ZOOM_OUT,
                        "pan_left_right": MotionPreset.PAN_LEFT_RIGHT,
                        "pan_lr": MotionPreset.PAN_LEFT_RIGHT,
                        "pan_right_left": MotionPreset.PAN_RIGHT_LEFT,
                        "pan_rl": MotionPreset.PAN_RIGHT_LEFT,
                    }
                    if is_century_old:
                        # Mandatory style rule: century_old_photograph stills stay STILL (no Ken Burns)
                        eff_motion = MotionPreset.STATIC
                    elif scene_motion_raw in motion_map:
                        eff_motion = motion_map[scene_motion_raw]
                    else:
                        eff_motion = cfg.motion_preset
                    zp = cls.build_zoompan_filter(
                        motion=eff_motion,
                        scene_index=i,
                        duration_sec=exact_dur,
                        fps=fps,
                        target_w=target_w,
                        target_h=target_h,
                        zoom_factor=cfg.motion_intensity
                    )
                    base_filter = f"{zp},format=yuv420p,setsar=1"

                # Per-scene transitions from director_plan.json (falls back to global preset only if unset)
                trans_filter = ""
                sc_t_in = str(getattr(sc, "transition_in", "") or "").strip().lower()
                sc_t_out = str(getattr(sc, "transition_out", "") or "").strip().lower()
                if (sc_t_in or sc_t_out) and exact_dur >= 1.0 and not use_slider:
                    t_parts = []
                    fade_dur = min(0.35, exact_dur * 0.25)
                    fade_out_st = max(0.0, exact_dur - fade_dur)
                    if sc_t_in in ("dip_black", "crossfade") and i > 0:
                        t_parts.append(f"fade=t=in:st=0:d={fade_dur:.3f}:color=black")
                    elif sc_t_in in ("flash_cut", "soft_flash") and i > 0:
                        if asset_kind == "image":
                            t_parts.append("eq=brightness='if(lt(t,0.28),0.72*exp(-10*t),0)':eval=frame")
                            foley_events.append((start_sec, "shutter"))
                        else:
                            t_parts.append(f"fade=t=in:st=0:d={min(0.18, exact_dur * 0.15):.3f}:color=white@0.6")
                    if sc_t_out == "dip_black":
                        t_parts.append(f"fade=t=out:st={fade_out_st:.3f}:d={fade_dur:.3f}:color=black")
                    trans_filter = ",".join(t_parts)
                elif trans_mode != TransitionStyle.CUT and exact_dur >= 1.0 and not use_slider:
                    chosen = trans_mode
                    if trans_mode == TransitionStyle.RANDOM:
                        chosen = rng.choice(["dip_black", "soft_fade", "soft_flash", "cut"])

                    fade_dur = min(0.35, exact_dur * 0.25)
                    fade_out_st = max(0.0, exact_dur - fade_dur)
                    if chosen == "dip_black" or chosen == TransitionStyle.DIP_TO_BLACK:
                        if i > 0:
                            trans_filter = f"fade=t=in:st=0:d={fade_dur:.3f}:color=black,fade=t=out:st={fade_out_st:.3f}:d={fade_dur:.3f}:color=black"
                        else:
                            trans_filter = f"fade=t=out:st={fade_out_st:.3f}:d={fade_dur:.3f}:color=black"
                    elif chosen == "soft_fade" or chosen == TransitionStyle.CROSSFADE:
                        if i > 0:
                            trans_filter = f"fade=t=in:st=0:d={fade_dur:.3f}:color=black"
                    elif chosen == "soft_flash":
                        if i > 0:
                            if asset_kind == "image":
                                # #16 Magnesium Flashbulb bloom decay
                                trans_filter = "eq=brightness='if(lt(t,0.28),0.72*exp(-10*t),0)':eval=frame"
                                foley_events.append((start_sec, "shutter"))
                            else:
                                flash_d = min(0.18, exact_dur * 0.15)
                                trans_filter = f"fade=t=in:st=0:d={flash_d:.3f}:color=white@0.6"

                # #6 Ink Rubber-Stamps & Typewriter Lower Thirds (on still-image scenes)
                stamp_png: Optional[Path] = None
                stamp_start = 0.45
                if asset_kind == "image" and not use_slider:
                    cue = detect_stamp_cue(sc, exact_dur)
                    if cue:
                        lbl, is_stamp = cue
                        stamp_png = create_stamp_or_lower_third_png(
                            lbl,
                            temp_dir / f"stamp_{i:04d}.png",
                            is_rubber_stamp=is_stamp,
                            target_w=target_w,
                            target_h=target_h,
                        )
                        stamp_start = 3.2 if exact_dur >= 5.5 else 0.45
                        if is_stamp:
                            foley_events.append((start_sec + stamp_start, "shutter"))

                full_filter = f"{base_filter},{trans_filter}" if trans_filter else base_filter

                seg_file = temp_dir / f"seg_{i:04d}.ts"
                use_nvenc = os.environ.get("VOXFORGE_USE_NVENC") == "1"
                v_enc = (
                    ["-c:v", "h264_nvenc", "-preset", "p1", "-rc", "vbr", "-cq", "19", "-b:v", "0"]
                    if use_nvenc
                    else ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "18"]
                )
                common_enc = [
                    *v_enc,
                    "-pix_fmt", "yuv420p",
                    "-colorspace", "bt709",
                    "-color_primaries", "bt709",
                    "-color_trc", "bt709",
                    "-color_range", "tv",
                    "-r", str(fps),
                    str(seg_file)
                ]
                overlay_path = getattr(sc, "overlay_video_path", None)
                has_overlay = bool(overlay_path and Path(overlay_path).exists())
                dshot = getattr(sc, "director_shot", None)
                narr_cue = getattr(dshot, "narrator_cue", None) if dshot else None
                want_narrator = has_narrator_ovl and (
                    (asset_kind == "video" and (narr_cue is None or narr_cue.get("show", True)))
                    or (getattr(sc, "is_framed_archival", False) and (narr_cue is None or narr_cue.get("show", True)))
                )
                if want_narrator:
                    extra_in = []
                    fc_parts = [f"[0:v]{full_filter}[v0]"]
                    cur_v = "v0"
                    in_idx = 1
                    if has_overlay:
                        ovl_dec = ["-c:v", "libvpx-vp9"] if str(overlay_path).lower().endswith(".webm") else []
                        extra_in.extend(ovl_dec + ["-i", str(overlay_path)])
                        fc_parts.append(
                            f"[{in_idx}:v]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:0x00000000,format=yuva420p,fps={fps}[vovl]"
                        )
                        fc_parts.append(f"[{cur_v}][vovl]overlay=x=0:y=0:shortest=1:format=auto[vov]")
                        cur_v = "vov"
                        in_idx += 1
                    cue_side = str((narr_cue or {}).get("side", "")).lower()
                    if cue_side == "left":
                        ox = "22"
                    elif cue_side == "right":
                        ox = "W-w-22"
                    else:
                        ox = "W-w-22" if (i % 3 != 1) else "22"
                    extra_in.extend(["-c:v", "libvpx-vp9", "-ss", f"{start_sec:.3f}", "-t", f"{exact_dur:.3f}", "-i", str(narrator_ovl)])
                    fc_parts.append(f"[{in_idx}:v]scale={narrator_w}:-1,format=yuva420p,setpts=PTS-STARTPTS[nhost]")
                    fc_parts.append(f"[{cur_v}][nhost]overlay=x={ox}:y=H-h+8:shortest=0:eof_action=repeat,trim=duration={exact_dur:.6f},setpts=PTS-STARTPTS[vout]")
                    base_in = ["-i", eff_asset_path] if asset_kind == "video" else ["-loop", "1", "-t", f"{exact_dur:.6f}", "-i", eff_asset_path]
                    seg_cmd = ["ffmpeg", "-y"] + base_in + extra_in + ["-an", "-filter_complex", ";".join(fc_parts), "-map", "[vout]"] + common_enc
                elif has_overlay:
                    ovl_dec = ["-c:v", "libvpx-vp9"] if str(overlay_path).lower().endswith(".webm") else []
                    ovl_fc = (
                        f"[0:v]{full_filter}[vbase];"
                        f"[1:v]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                        f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:0x00000000,format=yuva420p,fps={fps}[vovl];"
                        f"[vbase][vovl]overlay=x=0:y=0:shortest=1:format=auto[vout]"
                    )
                    if asset_kind == "video":
                        seg_cmd = ["ffmpeg", "-y", "-i", eff_asset_path] + ovl_dec + ["-i", str(overlay_path), "-an", "-filter_complex", ovl_fc, "-map", "[vout]"] + common_enc
                    else:
                        seg_cmd = ["ffmpeg", "-y", "-loop", "1", "-t", f"{exact_dur:.6f}", "-i", eff_asset_path] + ovl_dec + ["-i", str(overlay_path), "-an", "-filter_complex", ovl_fc, "-map", "[vout]"] + common_enc
                elif asset_kind == "video":
                    seg_cmd = ["ffmpeg", "-y", "-i", eff_asset_path, "-an", "-vf", full_filter] + common_enc
                elif use_slider and prev_path is not None:
                    # #12 Before vs. After Slider Wipe (prev_path -> eff_asset_path)
                    wipe_dur = min(1.8, exact_dur * 0.65)
                    fc = (
                        f"[0:v]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                        f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={fps},format=yuv420p[va];"
                        f"[1:v]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                        f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={fps},format=yuv420p[vb];"
                        f"[va][vb]overlay=x='-main_w+trunc(main_w*min(1,t/{wipe_dur:.3f}))':y=0,trim=duration={exact_dur:.6f},setpts=PTS-STARTPTS[vout]"
                    )
                    seg_cmd = [
                        "ffmpeg", "-y",
                        "-loop", "1", "-t", f"{exact_dur:.6f}", "-i", prev_path,
                        "-loop", "1", "-t", f"{exact_dur:.6f}", "-i", eff_asset_path,
                        "-filter_complex", fc, "-map", "[vout]"
                    ] + common_enc
                elif stamp_png is not None:
                    fc = (
                        f"[0:v]{full_filter}[vbase];"
                        f"[1:v]format=rgba[vst];"
                        f"[vbase][vst]overlay=x=0:y=0:enable='between(t,{stamp_start:.2f},{exact_dur:.2f})'[vout]"
                    )
                    seg_cmd = [
                        "ffmpeg", "-y",
                        "-loop", "1", "-t", f"{exact_dur:.6f}", "-i", eff_asset_path,
                        "-loop", "1", "-t", f"{exact_dur:.6f}", "-i", str(stamp_png),
                        "-filter_complex", fc, "-map", "[vout]"
                    ] + common_enc
                else:
                    seg_cmd = ["ffmpeg", "-y", "-loop", "1", "-t", f"{exact_dur:.6f}", "-i", eff_asset_path, "-vf", full_filter] + common_enc
                seg_tasks.append((i, seg_cmd, seg_file))

            def _run_seg(task_tuple):
                idx_s, cmd_s, out_s = task_tuple
                proc = subprocess.run(cmd_s, capture_output=True, text=True)
                if proc.returncode != 0:
                    raise RuntimeError(f"Failed encoding scene #{idx_s+1} motion segment:\n{proc.stderr}")
                return out_s

            seg_workers = 1 if (os.environ.get("VOXFORGE_USE_NVENC") == "1" or total_scenes <= 4) else 2
            done_segs = 0
            if seg_workers > 1:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=seg_workers) as seg_pool:
                    for sf in seg_pool.map(_run_seg, seg_tasks):
                        seg_files.append(sf)
                        done_segs += 1
                        if progress_callback:
                            pct = 5.0 + (done_segs / total_scenes) * 65.0
                            progress_callback(round(pct, 1), f"Rendering camera motion: Scene {done_segs}/{total_scenes} ({pct:.0f}%)")
            else:
                for task_tuple in seg_tasks:
                    sf = _run_seg(task_tuple)
                    seg_files.append(sf)
                    done_segs += 1
                    if progress_callback:
                        pct = 5.0 + (done_segs / total_scenes) * 65.0
                        progress_callback(round(pct, 1), f"Rendering camera motion: Scene {done_segs}/{total_scenes} ({pct:.0f}%)")

            # Phase 2: Create concat list for seamless demuxer joining
            concat_txt = temp_dir / "concat_list.txt"
            with open(concat_txt, "w", encoding="utf-8") as f:
                for sf in seg_files:
                    f.write(f"file '{sf.name}'\n")

            # Phase 3: Final Composite Pass with audio, visual overlays, and karaoke subtitles
            current_v = "[0:v]"
            filter_chains = []

            # #7 Global Cohesion Pass (light 16mm grain to preserve texture without inflating H.264 bitrate)
            filter_chains.append(f"{current_v}noise=alls=2:allf=t[v_grain]")
            current_v = "[v_grain]"

            # Overlays
            if cfg.video_overlay == VideoOverlay.SUBTLE_VIGNETTE:
                filter_chains.append(f"{current_v}vignette=PI/5[v_vig]")
                current_v = "[v_vig]"
            elif cfg.video_overlay == VideoOverlay.LETTERBOX_CINEMATIC:
                bar_h = int(target_h * 0.10)
                filter_chains.append(f"{current_v}drawbox=x=0:y=0:w={target_w}:h={bar_h}:color=black@1.0:t=fill,drawbox=x=0:y={target_h-bar_h}:w={target_w}:h={bar_h}:color=black@1.0:t=fill[v_lb]")
                current_v = "[v_lb]"

            # Subtitles
            sub_preset = getattr(cfg.subtitle_config, "preset", SubtitlePreset.NONE)
            if sub_preset != SubtitlePreset.NONE:
                effective_narration = narration
                if not effective_narration or not effective_narration.words:
                    effective_narration = SubtitleEngine.synthesize_narration_from_scenes(scenes)

                if effective_narration and effective_narration.words:
                    sub_file = str(temp_dir / "subtitles.ass")
                    SubtitleEngine.generate_ass_subtitles(
                        narration=effective_narration,
                        output_ass_path=sub_file,
                        config=cfg.subtitle_config,
                        target_w=target_w,
                        target_h=target_h,
                        scenes=scenes,
                        language=getattr(cfg, "language", "en"),
                    )
                    escaped_sub = escape_ffmpeg_filter_path(sub_file)
                    filter_chains.append(f"{current_v}ass='{escaped_sub}'[vfinal]")
                    current_v = "[vfinal]"

            # Calculate total expected duration
            total_duration = max(1.0, sum(sc.duration for sc in scenes))
            if narration and narration.duration_seconds > 0:
                total_duration = min(total_duration, narration.duration_seconds)

            # #7 Synthesized Micro-Foley SFX Track mixed quietly under voiceover (normalize=0 preserves full voiceover level)
            foley_wav = build_foley_wav(foley_events, total_duration + 1.0, temp_dir / "foley.wav")
            filter_chains.append("[1:a][2:a]amix=inputs=2:duration=first:dropout_transition=0:weights=1 0.15:normalize=0[afinal]")

            final_cmd = [
                "ffmpeg", "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_txt.name),
                "-i", str(audio_p.resolve()),
                "-i", str(foley_wav),
            ]

            if filter_chains:
                final_cmd.extend(["-filter_complex", ";\n".join(filter_chains), "-map", current_v, "-map", "[afinal]"])
            else:
                final_cmd.extend(["-map", "0:v", "-map", "1:a"])

            use_nvenc = os.environ.get("VOXFORGE_USE_NVENC") == "1"
            final_v_enc = (
                ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "24", "-maxrate", "4M", "-bufsize", "8M"]
                if use_nvenc
                else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
            )
            final_cmd.extend([
                *final_v_enc,
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-b:a", "192k",
                "-shortest",
                "-movflags", "+faststart",
                str(out_p.resolve())
            ])

            if progress_callback:
                progress_callback(72.0, "Compiling final video with audio & subtitles...")

            process = subprocess.Popen(
                final_cmd,
                cwd=str(temp_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                encoding="utf-8",
                errors="replace"
            )

            time_pattern = re.compile(r"time=(\d+):(\d+):(\d+\.\d+)")

            while True:
                line = process.stderr.readline()
                if not line and process.poll() is not None:
                    break
                if not line:
                    continue

                match = time_pattern.search(line)
                if match and total_duration > 0:
                    hrs = int(match.group(1))
                    mins = int(match.group(2))
                    secs = float(match.group(3))
                    current_sec = hrs * 3600 + mins * 60 + secs
                    pct = min(99.0, 72.0 + (current_sec / total_duration) * 27.0)
                    if progress_callback:
                        progress_callback(round(pct, 1), f"Finalizing render: {current_sec:.1f}s / {total_duration:.1f}s ({pct:.0f}%)")

            returncode = process.wait()
            if returncode != 0:
                err_output = process.stderr.read() if process.stderr else ""
                raise RuntimeError(f"FFmpeg final composite failed (exit code {returncode}):\n{err_output}")

            if progress_callback:
                progress_callback(100.0, f"Final video ready: {out_p.name}")

            return str(out_p.resolve())

        finally:
            # Cleanup temp directory
            shutil.rmtree(temp_dir, ignore_errors=True)


class VideoRenderWorker(QThread):
    """
    Background worker thread for asynchronous video rendering with Qt signals.
    """
    progress = Signal(float, str)
    finished = Signal(str)
    error = Signal(str)

    def __init__(
        self,
        scenes: List[VisualScene],
        audio_path: str,
        output_video_path: str,
        settings: Optional[VideoRenderSettings] = None,
        narration: Optional[NarrationData] = None,
        parent: Optional[QObject] = None
    ):
        super().__init__(parent)
        self.scenes = scenes
        self.audio_path = audio_path
        self.output_video_path = output_video_path
        self.settings = settings
        self.narration = narration
        self._is_cancelled = False

    def run(self):
        try:
            def cb(pct: float, msg: str):
                if not self._is_cancelled:
                    self.progress.emit(pct, msg)

            out_file = VideoRenderer.render_video_sync(
                scenes=self.scenes,
                audio_path=self.audio_path,
                output_video_path=self.output_video_path,
                settings=self.settings,
                narration=self.narration,
                progress_callback=cb
            )
            if not self._is_cancelled:
                self.finished.emit(out_file)
        except Exception as e:
            if not self._is_cancelled:
                self.error.emit(str(e))

    def cancel(self):
        self._is_cancelled = True

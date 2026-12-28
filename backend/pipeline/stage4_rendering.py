"""
Stage 4: Image Assignment and Local Video Rendering for PromptBeast.
Matches generated images to storyboard scenes, tracks missing assets,
and performs local FFmpeg compilation with Ken Burns motion, audio, and subtitles.
Zero Modal dependency.
"""
import os
import re
from pathlib import Path
from typing import List, Optional, Dict, Any, Callable

from app.models.scene import VisualScene
from app.models.timeline import NarrationData
from app.models.video_config import VideoRenderSettings
from app.core.video_renderer import VideoRenderer


class Stage4RenderingManager:
    """
    Stage 4: Manages image asset assignment and triggers local FFmpeg video rendering.
    """

    @classmethod
    def bind_images_from_directory(
        cls,
        scenes: List[VisualScene],
        images_dir: str
    ) -> Dict[str, Any]:
        """
        Auto-binds images in directory to scenes matching by scene_id or numeric index.
        Recognizes formats: 'scene_001.png', '001.png', 'scene-001.jpg', '1.jpg', 'shot_01.webp', etc.
        """
        img_p = Path(images_dir)
        if not img_p.exists() or not img_p.is_dir():
            return {
                "assigned": 0,
                "missing": len(scenes),
                "missing_scene_ids": [s.scene_id for s in scenes],
                "unassigned_files": []
            }

        valid_extensions = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
        files = [f for f in img_p.iterdir() if f.is_file() and f.suffix.lower() in valid_extensions]

        # Filter target scenes to image-requiring scenes when animated scenes exist so
        # sequential images (001.jpg..029.jpg) never overwrite pre-rendered map/motion clips.
        has_animated = any(
            getattr(s, "is_map_scene", False)
            or getattr(s, "is_motion_scene", False)
            or getattr(s, "is_stickadox_scene", False)
            for s in scenes
        )
        still_targets = [s for s in scenes if getattr(s, "needs_image_prompt", True)] if has_animated else list(scenes)

        # Map scene_id and integer index to scene objects
        scenes_by_id: Dict[str, VisualScene] = {}
        scenes_by_num: Dict[int, VisualScene] = {}

        for s in still_targets:
            scenes_by_id[s.scene_id.lower()] = s
            try:
                num = int(s.scene_id)
                scenes_by_num[num] = s
            except ValueError:
                pass
            if s.index:
                scenes_by_num[s.index] = s

        assigned_scenes = set()
        assigned_files = set()

        for f in sorted(files):
            stem = f.stem.lower()
            # Direct match
            if stem in scenes_by_id:
                scenes_by_id[stem].image_path = str(f.resolve())
                assigned_scenes.add(scenes_by_id[stem].scene_id)
                assigned_files.add(f.name)
                continue

            # Accurate extraction: handles '01_Wide...', '001.png', 'scene_002', 'shot3'
            from app.core.asset_manager import extract_scene_number_from_filename
            val = extract_scene_number_from_filename(f.name)
            if val in scenes_by_num:
                matched_s = scenes_by_num[val]
                matched_s.image_path = str(f.resolve())
                assigned_scenes.add(matched_s.scene_id)
                assigned_files.add(f.name)
                continue

        # When image count matches still_targets count exactly and some stills are still unassigned,
        # bind sorted files sequentially to still_targets (standard manual zip flow).
        if has_animated and len(files) == len(still_targets):
            still_missing_check = [s for s in still_targets if s.scene_id not in assigned_scenes and not s.image_path]
            if still_missing_check:
                assigned_scenes.clear()
                assigned_files.clear()
                for sc, f in zip(still_targets, sorted(files)):
                    sc.image_path = str(f.resolve())
                    assigned_scenes.add(sc.scene_id)
                    assigned_files.add(f.name)

        missing_ids = [s.scene_id for s in still_targets if s.scene_id not in assigned_scenes and not s.image_path]
        unassigned = [f.name for f in files if f.name not in assigned_files]

        return {
            "assigned": len(still_targets) - len(missing_ids),
            "missing": len(missing_ids),
            "missing_scene_ids": missing_ids,
            "unassigned_files": unassigned
        }

    @classmethod
    def validate_assets_for_rendering(
        cls,
        scenes: List[VisualScene],
        audio_path: Optional[str] = None,
        allow_placeholders: bool = False
    ) -> Dict[str, Any]:
        """
        Verifies that all scenes have valid non-placeholder assets and that audio is present.
        """
        return VideoRenderer.validate_assets_for_rendering(
            scenes=scenes,
            audio_path=audio_path,
            allow_placeholders=allow_placeholders,
        )

    @classmethod
    def render_video_local(
        cls,
        scenes: List[VisualScene],
        audio_path: str,
        output_video_path: str,
        settings: Optional[VideoRenderSettings] = None,
        narration: Optional[NarrationData] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None
    ) -> str:
        """
        Renders complete video locally using FFmpeg with Ken Burns effects, audio, and subtitles.
        Never calls Modal for video rendering.
        """
        if not VideoRenderer.is_ffmpeg_available():
            raise RuntimeError("Local FFmpeg executable not found in system PATH. Please ensure FFmpeg is installed.")

        allow_ph = bool(getattr(settings, "allow_placeholders", False)) if settings is not None else False
        qc = cls.validate_assets_for_rendering(scenes, audio_path=audio_path, allow_placeholders=allow_ph)
        if not qc["is_valid"]:
            raise RuntimeError(" | ".join(qc["errors"]))

        # Only generate placeholders when user explicitly opted in (allow_placeholders=True)
        temp_placeholder_dir = Path(output_video_path).parent / "temp_placeholders"
        if allow_ph:
            for idx, s in enumerate(scenes):
                has_rendered_vid = bool(getattr(s, "rendered_video_path", None)) and Path(s.rendered_video_path).exists()
                if has_rendered_vid:
                    continue
                if not s.image_path or not Path(s.image_path).exists():
                    temp_placeholder_dir.mkdir(parents=True, exist_ok=True)
                    ph_path = temp_placeholder_dir / f"placeholder_{s.scene_id}.png"
                    if not ph_path.exists():
                        VideoRenderer.create_placeholder_image(
                            output_path=str(ph_path),
                            scene_num=idx + 1,
                            scene_title=s.visual_subject or s.narration_excerpt[:40]
                        )
                    s.image_path = str(ph_path.resolve())

        # Execute local FFmpeg rendering
        rendered_file = VideoRenderer.render_video_sync(
            scenes=scenes,
            audio_path=audio_path,
            output_video_path=output_video_path,
            settings=settings,
            narration=narration,
            progress_callback=progress_callback
        )

        return rendered_file


"""
End-to-end tests for the Stickadox Studio + PromptBeast merger:
  - Strict Pydantic StickadoxSceneSpec enum fallbacks & duration locking
  - Speech.json word-timestamp extraction for lip-sync
  - Style-aware archival vs. vector routing
  - Real Playwright + FFmpeg 16:9 Stickadox rendering (all key templates)
  - ProjectManager / StoryboardExporter / AssetManager / VideoRenderer integration
"""
import json
from pathlib import Path
from PIL import Image

from app.core.asset_manager import AssetManager
from app.core.doc_effects import build_foley_wav
from app.core.export import StoryboardExporter
from app.core.project_manager import ProjectManager
from app.core.stickadox_engine import StickadoxEngine
from app.core.video_renderer import VideoRenderer
from app.models.scene import VisualScene
from app.models.timeline import NarrationData, WordTimestamp
from app.models.video_config import AspectRatio, MotionPreset, SubtitleConfig, SubtitlePreset, TransitionStyle, VideoRenderSettings


def test_stickadox_pydantic_clamps_invalid_enums_and_extracts_lipsync():
    sc = VisualScene(
        scene_id="010",
        start=10.0,
        end=13.5,
        duration=3.5,
        narration_excerpt="Two economies raced ahead.",
        visual_subject="Two economies racing",
        visual_modality="stickadox_scene",
    )
    nar = NarrationData(
        full_text="Two economies raced ahead.",
        duration_seconds=20.0,
        words=[
            WordTimestamp(word="Two", start=10.2, end=10.5),
            WordTimestamp(word="economies", start=10.6, end=11.3),
            WordTimestamp(word="outside", start=15.0, end=15.5),
        ],
    )
    spec = StickadoxEngine.normalize_spec(
        {
            "template": "NonExistentTemplate",
            "environment": "fake_room",
            "characters": [{"preset": "suit_man", "pose": "flying", "expression": "crazy"}],
            "sfxEvents": [{"time": 0.3, "preset": "laser_gun"}],
        },
        sc,
        width=1280,
        height=720,
        fps=24,
        style_id="3d_red_blue_stickman",
        narration=nar,
    )
    assert spec["template"] == "BlueprintHud"
    assert spec["environment"] == "blueprint_grid"
    assert spec["duration"] == 3.5
    assert spec["archive_grade"] is False
    assert spec["characters"][0]["preset"] == "protagonist_orange"
    assert spec["characters"][0]["pose"] == "idle"
    assert spec["sfxEvents"][0]["preset"] == "tick"
    assert len(spec["wordTimings"]) == 2
    assert spec["wordTimings"][0]["start"] == 0.2


def test_stickadox_style_aware_routing_and_persistence(tmp_path):
    sc_arch = VisualScene(
        scene_id="001", start=0.0, end=3.0, duration=3.0,
        visual_subject="Two runners in a marathon",
        narration_excerpt="Two runners start a marathon.",
        visual_modality="stickadox_scene",
    )
    spec_arch = StickadoxEngine.infer_spec(sc_arch, style_id="century_old_photograph")
    assert spec_arch["archive_grade"] is True
    assert spec_arch["characters"] == []

    spec_vec = StickadoxEngine.infer_spec(sc_arch, style_id="3d_red_blue_stickman")
    assert spec_vec["archive_grade"] is False
    assert len(spec_vec["characters"]) == 1
    assert spec_vec["characters"][0]["pose"] == "run"

    # Persistence + Copy All exclusion + AssetManager sequential binding
    sc_img = VisualScene(
        scene_id="002", start=3.0, end=6.0, duration=3.0,
        visual_subject="City street", narration_excerpt="A busy street.",
        visual_modality="cinematic_scene", prompt="Wide shot of a busy street.",
    )
    sc_arch.stickadox_spec = spec_arch
    sc_arch.stickadox_video_path = str(tmp_path / "stickadox_001.mp4")
    Path(sc_arch.stickadox_video_path).write_bytes(b"mp4")

    prompts_txt = StoryboardExporter.export_to_prompts_only([sc_arch, sc_img])
    assert "Wide shot of a busy street." in prompts_txt
    assert "Two runners" not in prompts_txt

    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    (proj_dir / "timeline.json").write_text(json.dumps(StoryboardExporter.export_to_timeline_json([sc_arch, sc_img])), encoding="utf-8")
    loaded = ProjectManager.load_project(str(proj_dir))
    assert loaded.state.scenes[0].is_stickadox_scene
    assert loaded.state.scenes[0].stickadox_video_path == sc_arch.stickadox_video_path

    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    Image.new("RGB", (320, 180), (50, 80, 110)).save(img_dir / "001.jpg")
    bound, _ = AssetManager.auto_bind_images_to_scenes([sc_arch, sc_img], img_dir)
    assert bound[0].stickadox_video_path == sc_arch.stickadox_video_path
    assert bound[1].image_path and Path(bound[1].image_path).name == "001.jpg"


def test_stickadox_16_9_render_and_video_splice(tmp_path):
    assert StickadoxEngine.is_available()
    sc_stk = VisualScene(
        scene_id="001", start=0.0, end=2.0, duration=2.0,
        visual_subject="Economic Shockwave",
        narration_excerpt="Inflation spiked rapidly across the board.",
        visual_modality="stickadox_scene",
        stickadox_spec={
            "template": "SideStage",
            "environment": "boardroom",
            "particleMode": "dust",
            "timeBadge": "1983",
            "calloutText": {"text": "ECONOMIC SHOCKWAVE", "color": "#FFBA6B", "y": 240},
            "characters": [
                {"id": "c1", "preset": "executive_suit", "x": 540, "y": 1300, "scale": 1.45, "facing": "right", "pose": "panic", "expression": "shocked", "mouthMode": "talk_cadence"}
            ],
            "shakeAt": [0.5],
            "sfxEvents": [{"time": 0.5, "preset": "boom"}],
        },
    )
    stk_dir = tmp_path / "stickadox"
    count = StickadoxEngine.render_all_stickadox_scenes([sc_stk], stk_dir, width=640, height=360, fps=24)
    assert count == 1
    assert sc_stk.stickadox_video_path and Path(sc_stk.stickadox_video_path).exists()

    img2 = tmp_path / "img2.jpg"
    Image.new("RGB", (640, 360), (80, 100, 120)).save(img2)
    sc2 = VisualScene(scene_id="002", start=2.0, end=4.0, duration=2.0, visual_subject="Aftermath", narration_excerpt="Aftermath.", image_path=str(img2))

    vo = build_foley_wav([], 4.0, tmp_path / "vo.wav")
    out_mp4 = tmp_path / "merged.mp4"
    cfg = VideoRenderSettings(
        aspect_ratio=AspectRatio.LANDSCAPE_16_9,
        fps=24,
        motion_preset=MotionPreset.STATIC,
        transition_style=TransitionStyle.CUT,
        subtitle_config=SubtitleConfig(preset=SubtitlePreset.NONE),
    )
    res = VideoRenderer.render_video_sync([sc_stk, sc2], str(vo), str(out_mp4), settings=cfg)
    assert Path(res).exists() and Path(res).stat().st_size > 15000

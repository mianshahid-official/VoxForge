"""
End-to-end tests for all 8 Tier-1 Documentary Modules:
  #1 Document Highlighter, #9 Redacted Reveal, #5 Stat/Timeline,
  #6 Ink Rubber-Stamps & Lower Thirds, #8 Photo Pile, #12 Slider Wipe,
  #16 Magnesium Flashbulb, #7 Global Cohesion & Micro-Foley SFX.
"""
from pathlib import Path
from PIL import Image

from app.core.doc_effects import (
    build_foley_wav,
    build_photo_pile_image,
    create_stamp_or_lower_third_png,
    detect_stamp_cue,
    is_slider_wipe_scene,
)
from app.core.motion_engine import MotionGraphicsEngine
from app.core.video_renderer import VideoRenderer
from app.models.scene import VisualScene
from app.models.video_config import AspectRatio, MotionPreset, SubtitleConfig, SubtitlePreset, TransitionStyle, VideoRenderSettings


def _make_img(path: Path, color: tuple) -> str:
    img = Image.new("RGB", (640, 360), color)
    img.save(path, "JPEG")
    return str(path)


def test_motion_spec_builders():
    sc_doc = VisualScene(
        scene_id="001", start=0.0, end=3.0, duration=3.0,
        visual_subject="1953 Land Reform Act",
        narration_excerpt="Taiwan passed the Land to the Tiller Act in 1953.",
        visual_modality="historical_document",
    )
    spec_doc = MotionGraphicsEngine.build_motion_spec(sc_doc)
    assert spec_doc["kind"] == "document_highlighter"

    sc_red = VisualScene(
        scene_id="002", start=3.0, end=6.0, duration=3.0,
        visual_subject="Martial Law Decree",
        narration_excerpt="He declared martial law and banned independent newspapers.",
        visual_modality="historical_document",
    )
    spec_red = MotionGraphicsEngine.build_motion_spec(sc_red)
    assert spec_red["kind"] == "redacted_reveal"
    assert spec_red["stamp"] == "MARTIAL LAW"

    sc_stat = VisualScene(
        scene_id="003", start=6.0, end=9.0, duration=3.0,
        visual_subject="Foreign Debt Explosion",
        narration_excerpt="Between 1972 and 1983, debt exploded from $2 billion to $28 billion.",
        visual_modality="data_counter",
    )
    spec_stat = MotionGraphicsEngine.build_motion_spec(sc_stat)
    assert spec_stat["kind"] == "stat_timeline"
    assert spec_stat["start_year"] == 1972
    assert spec_stat["end_year"] == 1983
    assert spec_stat["start_value"] == 2
    assert spec_stat["target_value"] == 28


def test_doc_effects_helpers(tmp_path):
    sc_stamp = VisualScene(
        scene_id="001", start=0.0, end=3.5, duration=3.5,
        visual_subject="Declaration of Independence",
        narration_excerpt="Independence was declared in 1966.",
    )
    cue = detect_stamp_cue(sc_stamp, 3.5)
    assert cue == ("INDEPENDENCE", True)

    png = create_stamp_or_lower_third_png("INDEPENDENCE", tmp_path / "stamp.png", True, 640, 360)
    assert png.exists() and png.stat().st_size > 0

    imgs = [_make_img(tmp_path / f"p{i}.jpg", (40 * i, 80, 120)) for i in range(1, 4)]
    pile = build_photo_pile_image(imgs, tmp_path / "pile.jpg", 640, 360)
    assert pile.exists() and pile.stat().st_size > 0

    sc_cmp = VisualScene(
        scene_id="004", start=0.0, end=3.0, duration=3.0,
        visual_subject="Two nations traded places",
        narration_excerpt="Over 50 years, the two neighbors traded places.",
    )
    assert is_slider_wipe_scene(sc_cmp, "image", 3.0)

    wav = build_foley_wav([(0.2, "parchment"), (1.5, "shutter")], 3.0, tmp_path / "foley.wav")
    assert wav.exists() and wav.stat().st_size > 1000


def test_end_to_end_motion_engine_and_video_renderer(tmp_path):
    # 1. Render 1 real motion graphic via Playwright + FFmpeg
    sc_motion = VisualScene(
        scene_id="001", start=0.0, end=2.0, duration=2.0,
        visual_subject="Secret 1972 Martial Law Decree",
        narration_excerpt="On September 21, 1972, Marcos declared martial law.",
        visual_modality="historical_document",
    )
    motion_dir = tmp_path / "motion"
    rendered = MotionGraphicsEngine.render_all_motion_scenes([sc_motion], motion_dir, width=640, height=360, fps=24)
    assert rendered == 1
    assert sc_motion.motion_video_path and Path(sc_motion.motion_video_path).exists()

    # 2. Build still-image scenes triggering Photo Pile, Slider Wipe, Stamp, Flash, and Foley
    img1 = _make_img(tmp_path / "img1.jpg", (120, 60, 40))
    img2 = _make_img(tmp_path / "img2.jpg", (40, 120, 80))
    img3 = _make_img(tmp_path / "img3.jpg", (60, 80, 150))
    img4 = _make_img(tmp_path / "img4.jpg", (150, 120, 40))

    scenes = [
        sc_motion,
        VisualScene(scene_id="002", start=2.0, end=3.5, duration=1.5, visual_subject="Item 1", narration_excerpt="First textiles.", image_path=img1),
        VisualScene(scene_id="003", start=3.5, end=5.0, duration=1.5, visual_subject="Item 2", narration_excerpt="Then shoes.", image_path=img2),
        VisualScene(scene_id="004", start=5.0, end=6.5, duration=1.5, visual_subject="Item 3", narration_excerpt="And radios.", image_path=img3),
        VisualScene(scene_id="005", start=6.5, end=9.5, duration=3.0, visual_subject="Two nations traded places", narration_excerpt="The two neighbors traded places.", image_path=img4),
        VisualScene(scene_id="006", start=9.5, end=12.5, duration=3.0, visual_subject="Economic Crisis", narration_excerpt="A massive crisis hit in 1983.", image_path=img1, overlay_specs=[{"engine": "motion", "kind": "stat_timeline", "headline": "CRISIS JUMP", "start_value": 2, "target_value": 28, "suffix": "%"}]),
    ]
    ovl_rendered = MotionGraphicsEngine.render_overlay_scenes(scenes, tmp_path / "overlays", width=640, height=360, fps=24)
    assert ovl_rendered == 1
    assert scenes[-1].overlay_video_path and Path(scenes[-1].overlay_video_path).exists()

    # Synthesize 12.5s silent wav voiceover
    vo_wav = build_foley_wav([], 12.5, tmp_path / "voice.wav")
    out_mp4 = tmp_path / "final_doc.mp4"
    cfg = VideoRenderSettings(
        aspect_ratio=AspectRatio.LANDSCAPE_16_9,
        fps=24,
        motion_preset=MotionPreset.STATIC,
        transition_style=TransitionStyle.RANDOM,
        subtitle_config=SubtitleConfig(preset=SubtitlePreset.NONE),
    )
    res_path = VideoRenderer.render_video_sync(scenes, str(vo_wav), str(out_mp4), settings=cfg)
    assert Path(res_path).exists() and Path(res_path).stat().st_size > 20000

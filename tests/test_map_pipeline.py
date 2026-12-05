"""
Automated tests for Script Beanie's integrated Map Animation pipeline:
- Scene modality & map_spec normalization (RUSSIA (Siberia), offshore zoom guard)
- Prompt export & Copy All exclusion of map-rendered scenes
- AssetManager auto-binding of sequential zip images to non-map scenes + map MP4s to map scenes
- VideoRenderer FFmpeg splicing of map MP4 clips alongside Ken Burns image clips
"""
import subprocess
from pathlib import Path
from PIL import Image

from app.models.scene import VisualScene
from app.models.video_config import VideoRenderSettings, AspectRatio, MotionPreset, TransitionStyle
from app.core.export import StoryboardExporter
from app.core.asset_manager import AssetManager
from app.core.map_engine import MapEngine
from app.core.project_manager import ProjectManager
from app.core.video_renderer import VideoRenderer


def _make_scene(idx: int, start: float, end: float, modality: str = "cinematic_scene", subject: str = "") -> VisualScene:
    return VisualScene(
        scene_id=f"{idx:03d}",
        index=idx,
        start=start,
        end=end,
        duration=round(end - start, 2),
        narration_excerpt=f"Narration for scene {idx}",
        visual_subject=subject or f"Scene {idx} subject",
        visual_modality=modality,
        prompt=f"Detailed archival photograph prompt for scene {idx}",
    )


def test_map_spec_normalization_rules():
    sc = _make_scene(1, 0.0, 5.0, modality="tactical_map", subject="Siberia oil fields")
    spec = MapEngine.normalize_map_spec(
        {
            "engine": "mapcast",
            "highlights": [{"country": "Russia", "label": "SIBERIA"}],
        },
        sc,
    )
    assert spec["highlights"][0]["label"] == "RUSSIA\n(Siberia)"
    assert spec["basemap"] == "paper"

    sc_offshore = _make_scene(2, 5.0, 10.0, modality="tactical_map", subject="Ekofisk rig")
    spec_off = MapEngine.normalize_map_spec(
        {
            "engine": "geomap",
            "camera": {"centerA": [3.21, 56.54], "zoomA": 9.0, "zoomB": 9.5, "offshore": True},
        },
        sc_offshore,
    )
    assert spec_off["camera"]["zoomA"] <= 6.2
    assert spec_off["camera"]["zoomB"] <= 6.0


def test_prompts_only_excludes_map_scenes():
    scenes = [
        _make_scene(1, 0.0, 4.0, modality="cinematic_scene"),
        _make_scene(2, 4.0, 9.0, modality="tactical_map", subject="Norway vs Russia split map"),
        _make_scene(3, 9.0, 13.0, modality="cinematic_scene"),
        _make_scene(4, 13.0, 18.0, modality="tactical_map", subject="Siberian pipeline"),
        _make_scene(5, 18.0, 22.0, modality="cinematic_scene"),
    ]
    scenes[1].map_video_path = "C:/fake/maps/scene_002.mp4"

    prompts_txt = StoryboardExporter.export_to_prompts_only(scenes)
    lines = [l for l in prompts_txt.strip().splitlines() if l.strip()]

    # Only 3 non-map scenes should be exported, numbered 01, 02, 03
    assert len(lines) == 3
    assert lines[0].startswith("01 Detailed archival photograph prompt for scene 1")
    assert lines[1].startswith("02 Detailed archival photograph prompt for scene 3")
    assert lines[2].startswith("03 Detailed archival photograph prompt for scene 5")
    assert "scene 2" not in prompts_txt.lower()
    assert "scene 4" not in prompts_txt.lower()


def test_asset_manager_binds_map_mp4_and_sequential_images(tmp_path: Path):
    images_dir = tmp_path / "images"
    maps_dir = tmp_path / "maps"
    images_dir.mkdir()
    maps_dir.mkdir()

    # User copied 3 prompts -> downloaded zip with 3 sequential images: 001.png, 002.png, 003.png
    for idx in (1, 2, 3):
        Image.new("RGB", (160, 90), color=(30 * idx, 40, 50)).save(images_dir / f"{idx:03d}.png")

    # Map scenes 002 and 004 already have rendered map MP4s
    (maps_dir / "scene_002.mp4").write_bytes(b"fake_mp4_2")
    (maps_dir / "scene_004.mp4").write_bytes(b"fake_mp4_4")

    scenes = [
        _make_scene(1, 0.0, 4.0, modality="cinematic_scene"),
        _make_scene(2, 4.0, 9.0, modality="tactical_map"),
        _make_scene(3, 9.0, 13.0, modality="cinematic_scene"),
        _make_scene(4, 13.0, 18.0, modality="tactical_map"),
        _make_scene(5, 18.0, 22.0, modality="cinematic_scene"),
    ]

    bound, count = AssetManager.auto_bind_images_to_scenes(scenes, str(images_dir), maps_folder=str(maps_dir))
    assert count == 5

    # Non-map scenes 1, 3, 5 get sequential images 001.png, 002.png, 003.png
    assert Path(bound[0].image_path).name == "001.png"
    assert Path(bound[2].image_path).name == "002.png"
    assert Path(bound[4].image_path).name == "003.png"

    # Map scenes 2, 4 get their map MP4s and no still image
    assert bound[1].image_path is None
    assert Path(bound[1].map_video_path).name == "scene_002.mp4"
    assert bound[3].image_path is None
    assert Path(bound[3].map_video_path).name == "scene_004.mp4"


def test_video_renderer_splices_map_mp4_and_still_image(tmp_path: Path):
    if not VideoRenderer.is_ffmpeg_available():
        return

    img_path = tmp_path / "001.png"
    Image.new("RGB", (640, 360), color=(120, 90, 60)).save(img_path)

    map_mp4 = tmp_path / "scene_002.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x2B5B84:s=640x360:d=2.0:r=24",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(map_mp4),
        ],
        check=True,
        capture_output=True,
    )

    audio_wav = tmp_path / "audio.wav"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
            "-t", "4.0", str(audio_wav),
        ],
        check=True,
        capture_output=True,
    )

    sc1 = _make_scene(1, 0.0, 2.0, modality="cinematic_scene")
    sc1.image_path = str(img_path)
    sc2 = _make_scene(2, 2.0, 4.0, modality="tactical_map")
    sc2.map_video_path = str(map_mp4)

    out_mp4 = tmp_path / "final.mp4"
    cfg = VideoRenderSettings(
        aspect_ratio=AspectRatio.LANDSCAPE_16_9,
        fps=24,
        motion_preset=MotionPreset.STATIC,
        transition_style=TransitionStyle.CUT,
    )
    VideoRenderer.render_video_sync([sc1, sc2], str(audio_wav), str(out_mp4), settings=cfg)
    assert out_mp4.exists() and out_mp4.stat().st_size > 1000


def test_word_boundary_heuristics_avoid_false_positives():
    sc = _make_scene(10, 0.0, 4.0, modality="tactical_map", subject="Workers' strike and ownership dispute")
    sc.narration_excerpt = "The partnership faced a workers' strike over railroaded contracts."
    spec = MapEngine.infer_map_spec(sc)
    # Bare 'strike' and 'railroaded' must NOT trigger blast/explosion geomap scene
    assert spec["engine"] == "mapcast"


def test_thumbnail_excluded_from_sequential_binding(tmp_path: Path):
    images_dir = tmp_path / "images"
    maps_dir = tmp_path / "maps"
    images_dir.mkdir()
    maps_dir.mkdir()

    # 000_thumbnail.png must NOT shift 001.png / 002.png
    Image.new("RGB", (160, 90), color=(255, 0, 0)).save(images_dir / "000_thumbnail.png")
    Image.new("RGB", (160, 90), color=(0, 255, 0)).save(images_dir / "001.png")
    Image.new("RGB", (160, 90), color=(0, 0, 255)).save(images_dir / "002.png")
    (maps_dir / "scene_002.mp4").write_bytes(b"fake_mp4")

    scenes = [
        _make_scene(1, 0.0, 4.0, modality="cinematic_scene"),
        _make_scene(2, 4.0, 8.0, modality="tactical_map"),
        _make_scene(3, 8.0, 12.0, modality="cinematic_scene"),
    ]
    bound, count = AssetManager.auto_bind_images_to_scenes(scenes, str(images_dir), maps_folder=str(maps_dir))
    assert count == 3
    assert Path(bound[0].image_path).name == "001.png"
    assert Path(bound[1].map_video_path).name == "scene_002.mp4"
    assert Path(bound[2].image_path).name == "002.png"


def test_project_manager_load_preserves_map_fields(tmp_path: Path):
    import json
    proj_dir = tmp_path / "proj_test"
    proj_dir.mkdir()
    (proj_dir / "project.json").write_text(json.dumps({"project_id": "proj_test", "name": "Test"}), encoding="utf-8")

    sc_map = _make_scene(1, 0.0, 5.0, modality="tactical_map", subject="Norway vs Russia")
    sc_map.map_spec = {"engine": "mapcast", "basemap": "paper"}
    sc_map.map_video_path = str(tmp_path / "scene_001.mp4")

    tl = StoryboardExporter.export_to_timeline_json([sc_map])
    (proj_dir / "timeline.json").write_text(json.dumps(tl), encoding="utf-8")

    loaded = ProjectManager.load_project(str(proj_dir))
    assert len(loaded.state.scenes) == 1
    s0 = loaded.state.scenes[0]
    assert s0.visual_modality == "tactical_map"
    assert s0.is_map_scene
    assert s0.map_spec == {"engine": "mapcast", "basemap": "paper"}
    assert s0.map_video_path == sc_map.map_video_path


def test_retry_failed_detector_catches_errors_and_1line_stubs():
    from app.ui.widgets.prompt_grid import PromptGridWidget

    ok_sc = _make_scene(1, 0.0, 4.0)
    ok_sc.prompt = "A wide archival photograph capturing " + "word " * 160
    ok_sc.generation_status = "generated"
    assert not PromptGridWidget.is_failed_or_incomplete_scene(ok_sc)

    err_sc = _make_scene(2, 4.0, 8.0)
    err_sc.generation_status = "error"
    assert PromptGridWidget.is_failed_or_incomplete_scene(err_sc)

    skip_sc = _make_scene(3, 8.0, 12.0)
    skip_sc.prompt = "[Prompt Generation Skipped / Rate Limited]\nSubject: Test"
    assert PromptGridWidget.is_failed_or_incomplete_scene(skip_sc)

    stub_sc = _make_scene(4, 12.0, 16.0)
    stub_sc.prompt = "Shares in four big corporations. Setting: Boardroom. Rendered in Century-Old Photograph visual aesthetic."
    stub_sc.generation_status = "generated"
    assert PromptGridWidget.is_failed_or_incomplete_scene(stub_sc)


def test_regenerate_single_scene_raises_instead_of_1line_stub():
    import pytest
    from backend.pipeline.stage3_prompt_generation import Stage3PromptGenerator

    class _FailingEngine:
        default_model = "dummy"
        def generate_text(self, *args, **kwargs):
            raise RuntimeError("Rate limited")

    sc = _make_scene(1, 0.0, 4.0)
    sc.prompt = ""
    with pytest.raises(RuntimeError):
        Stage3PromptGenerator.regenerate_single_scene(scene=sc, engine=_FailingEngine())
    assert sc.generation_status == "error"


def test_stage2_describe_scene_batch_formats_prompt_and_parses_map_spec():
    import json
    from backend.pipeline.stage2_visual_storyboard import Stage2VisualStoryboard

    class _MockStage2Engine:
        def generate_text(self, prompt: str, **kwargs) -> str:
            assert "tactical_map" in prompt
            return json.dumps([
                {
                    "scene_id": "001",
                    "environment": "Botswana border",
                    "characters": [],
                    "visual_subject": "Botswana and Zimbabwe border map",
                    "visual_idea": "Highlight Botswana and Zimbabwe",
                    "visual_description": "Archival parchment map highlighting Botswana and Zimbabwe side by side.",
                    "camera_framing": "Top-down map",
                    "visual_modality": "tactical_map",
                    "map_spec": {
                        "engine": "mapcast",
                        "basemap": "paper",
                        "highlights": [{"country": "Botswana"}, {"country": "Zimbabwe"}],
                    },
                }
            ])

    sc1 = _make_scene(1, 0.0, 4.0, subject="Botswana vs Zimbabwe")
    res = Stage2VisualStoryboard._describe_scene_batch(
        [sc1], [sc1], {"001": 0}, "Summary: Botswana vs Zimbabwe", _MockStage2Engine()
    )
    assert "001" in res
    assert res["001"]["visual_modality"] == "tactical_map"
    assert res["001"]["map_spec"]["engine"] == "mapcast"


def test_repair_and_parse_json_recovers_truncated_stage1_bible():
    from backend.inference.engine import BaseInferenceEngine

    truncated = (
        '{\n'
        '  "story_bible": {\n'
        '    "logline": "Botswana vs Zimbabwe economic history",\n'
        '    "genre_and_tone": "Historical Documentary"\n'
        '  },\n'
        '  "characters": [\n'
        '    {"name": "Seretse Khama", "physical_description": "Dignified statesman"},\n'
        '    {"name": "Robert Mugabe", "physical_description": "Tailored suit'
    )
    parsed = BaseInferenceEngine.repair_and_parse_json(truncated)
    assert parsed["story_bible"]["logline"] == "Botswana vs Zimbabwe economic history"
    assert len(parsed["characters"]) >= 1
    assert parsed["characters"][0]["name"] == "Seretse Khama"


def test_job_create_request_has_aspect_ratio_default():
    from app.ai.schemas import JobCreateRequest

    req = JobCreateRequest(project_name="Demo", story_text="Once upon a time")
    assert req.aspect_ratio == "16:9"


def test_prompt_grid_renders_cards_and_toggles_modality():
    from PySide6.QtWidgets import QApplication
    from app.ui.widgets.prompt_grid import PromptGridWidget

    app = QApplication.instance() or QApplication([])
    grid = PromptGridWidget()
    sc1 = _make_scene(1, 0.0, 4.0, subject="Botswana border map", modality="tactical_map")
    sc2 = _make_scene(2, 4.0, 8.0, subject="Kalahari desert", modality="cinematic_scene")
    grid.load_scenes([sc1, sc2], force=True)
    app.processEvents()

    assert len(grid._card_widgets) == 2
    card0 = grid._card_widgets[0]
    assert card0.scene.is_map_scene
    card0._on_toggle_modality()
    assert card0.scene.is_stickadox_scene
    card0._on_toggle_modality()
    assert not card0.scene.is_map_scene and not card0.scene.is_stickadox_scene
    card0._on_toggle_modality()
    assert card0.scene.is_map_scene


def test_normalize_map_spec_handles_string_highlights_and_camera():
    from app.core.map_engine import MapEngine

    sc = _make_scene(53, 0.0, 2.94, subject="Luzon Strait", modality="tactical_map")
    spec = MapEngine.normalize_map_spec(
        {"engine": "mapcast", "highlights": ["Taiwan", "Philippines"]},
        sc,
    )
    assert spec["highlights"][0]["country"] == "Taiwan"
    assert spec["highlights"][1]["country"] == "Philippines"

    geomap_spec = MapEngine.normalize_map_spec(
        {"engine": "geomap", "camera": "push-in"},
        sc,
    )
    assert geomap_spec["camera"] == {}


def test_direct_map_spec_with_llm_builds_geomap_arrows():
    import json
    from app.core.map_engine import MapEngine

    class _MockDirectorEngine:
        def generate_text(self, prompt: str, system_prompt=None, temperature=None, max_tokens=None) -> str:
            assert "Zululand" in prompt
            return json.dumps({
                "engine": "geomap",
                "theme": "oldatlas",
                "camera": {"centerA": [31.0, -28.5], "centerB": [26.0, -24.0], "zoomA": 4.4, "zoomB": 5.5, "pitch": 32, "bearing": 0},
                "banner": {"tab": "1820s", "title": "MFECANE EXPANSION", "sub": "Southern African High Plateau"},
                "layers": [
                    {"kind": "line", "anim": "draw", "start": 0.3, "duration": 2.2, "geom": {"type": "LineString", "coordinates": [[31.4, -28.3], [25.9, -24.6]]}, "style": {"color": "#b91c1c", "width": 5, "arrow": True}}
                ],
            })
        def repair_and_parse_json(self, raw: str):
            return json.loads(raw)

    sc = _make_scene(45, 0.0, 4.46, subject="Crimson arrows expanding outward from Zululand", modality="tactical_map")
    spec = MapEngine.direct_map_spec_with_llm(sc, story_context="Botswana vs Zimbabwe", style_name="Century-Old Photograph", engine=_MockDirectorEngine())
    assert spec["engine"] == "geomap"
    assert spec["layers"][0]["anim"] == "draw"
    assert spec["banner"]["title"] == "MFECANE EXPANSION"


def test_prompt_grid_dual_progress_bars_and_map_path_check(tmp_path):
    from PySide6.QtWidgets import QApplication
    from app.ui.widgets.prompt_grid import PromptGridWidget

    app = QApplication.instance() or QApplication([])
    grid = PromptGridWidget()
    grid.show_progress("[PROMPTS] Starting...", 5.0)
    grid.update_progress("[MAP] Rendering map 1/2...", 50.0)
    grid.update_progress("[PROMPTS] Batch 2/10...", 20.0)

    assert grid.live_progress_bar.value() == 20
    assert grid.map_progress_bar.value() == 50
    assert "Rendering map 1/2" in grid.map_progress_msg_lbl.text()

    sc_map = _make_scene(1, 0.0, 4.0, subject="Map", modality="tactical_map")
    assert PromptGridWidget.is_failed_or_incomplete_scene(sc_map)
    mp4 = tmp_path / "scene_001.mp4"
    mp4.write_bytes(b"mp4")
    sc_map.map_video_path = str(mp4)
    assert not PromptGridWidget.is_failed_or_incomplete_scene(sc_map)


def test_gemini_engine_batch_size_and_stage3_failover():
    import json
    from app.ai.gemini_engine import GeminiEngine
    from backend.pipeline.stage3_prompt_generation import Stage3PromptGeneration, derive_stage3_batch_size

    gem = GeminiEngine(keys=["AIzaDummyKeyForUnitTest123"])
    assert gem.current_effective_max_tokens(950) == 8192
    assert derive_stage3_batch_size(gem, 15) == 15

    class _RateLimitedGroq:
        def current_effective_max_tokens(self, baseline=950):
            return 800
        def generate_text(self, *args, **kwargs):
            raise RuntimeError("Rate limit wait budget exceeded")

    class _MockGeminiFallback:
        def current_effective_max_tokens(self, baseline=8192):
            return 8192
        def generate_text(self, prompt: str, **kwargs):
            return json.dumps([
                {"scene_id": "001", "prompt": "Wide archival photograph of desert landscape " + "word " * 160},
                {"scene_id": "002", "prompt": "Medium archival photograph of mud-brick village " + "word " * 160},
            ])

    scenes = [_make_scene(1, 0.0, 4.0, subject="Desert"), _make_scene(2, 4.0, 8.0, subject="Village")]
    for s in scenes:
        s.prompt = ""
    out = Stage3PromptGeneration.execute(
        storyboard=scenes,
        engine=_RateLimitedGroq(),
        batch_size=1,
        skip_qc=True,
        allow_partial=True,
        fallback_engine=_MockGeminiFallback(),
    )
    assert all(s.generation_status == "generated" and len(s.prompt.split()) >= 150 for s in out)

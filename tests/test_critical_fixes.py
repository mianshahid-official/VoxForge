"""Verification tests for the 6 critical VoxForge fixes."""
import builtins
import json
import os
import symtable
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from app.config.settings import SettingsManager
from app.core.asset_manager import AssetManager
from app.core.project_manager import ProjectManager
from app.core.video_renderer import VideoRenderer
from app.models.job import JobStatus
from app.models.scene import VisualScene
from app.models.video_config import VideoRenderSettings
from backend.pipeline.stage4_rendering import Stage4RenderingManager


def _sc(num: int, mod: str = "cinematic_scene", prompt: str = "Valid detailed archival prompt") -> VisualScene:
    return VisualScene(
        scene_id=f"{num:03d}",
        start=float((num - 1) * 3),
        end=float(num * 3),
        duration=3.0,
        narration_excerpt=f"Scene {num} spoken text.",
        visual_subject=f"Subject {num}",
        visual_modality=mod,
        prompt=prompt,
    )


def test_fix1_env_keys_not_written_to_repo_and_corrupt_preserved(tmp_path, monkeypatch):
    fake_profile = tmp_path / "home" / "settings.json"
    fake_repo = tmp_path / "repo" / "config" / "user_settings.json"
    monkeypatch.setattr(SettingsManager, "get_settings_file_path", classmethod(lambda cls: fake_profile))
    monkeypatch.setattr(SettingsManager, "get_legacy_repo_settings_path", classmethod(lambda cls: fake_repo))
    monkeypatch.setenv("GROQ_API_KEYS", "gsk_env_alpha,gsk_env_beta")
    monkeypatch.setenv("GEMINI_API_KEYS", "AIza_env_gamma")

    loaded = SettingsManager.load_settings()
    assert loaded.api_keys == ["gsk_env_alpha", "gsk_env_beta"]
    assert loaded.gemini_api_keys == ["AIza_env_gamma"]
    assert not fake_repo.exists(), "load_settings() must NEVER write keys to repo file"
    assert not fake_profile.exists(), "load_settings() must be read-only on missing profile"

    # Corrupt settings file must NOT be overwritten; must be backed up and error reported
    fake_profile.parent.mkdir(parents=True, exist_ok=True)
    corrupt_payload = '{"api_keys": ["gsk_preserved_secret"], BROKEN_JSON'
    fake_profile.write_text(corrupt_payload, encoding="utf-8")

    reloaded = SettingsManager.load_settings()
    assert fake_profile.read_text(encoding="utf-8") == corrupt_payload
    assert SettingsManager.last_load_error is not None
    assert SettingsManager.last_backup_path is not None
    assert Path(SettingsManager.last_backup_path).exists()
    assert reloaded.api_keys == ["gsk_env_alpha", "gsk_env_beta"]


def test_fix2_pipeline_symtable_no_undefined_names():
    builtin_names = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__spec__"}
    errors = []
    for path in sorted(Path("backend/pipeline").glob("*.py")):
        tbl = symtable.symtable(path.read_text(encoding="utf-8"), str(path), "exec")

        def _check(st, outer):
            cur = set(outer)
            for sym in st.get_symbols():
                if sym.is_assigned() or sym.is_parameter() or sym.is_imported() or sym.is_namespace():
                    cur.add(sym.get_name())
            for sym in st.get_symbols():
                name = sym.get_name()
                if sym.is_global() and sym.is_referenced() and name not in cur and name not in builtin_names:
                    errors.append(f"{path} ({st.get_name()}): {name}")
            for child in st.get_children():
                _check(child, cur)

        _check(tbl, set())

    assert not errors, f"Undefined names found: {errors}"


def test_fix3_manifest_binding_out_of_order_missing_and_duplicates(tmp_path):
    scenes = [_sc(i) for i in range(1, 7)]
    images_dir = tmp_path / "images"
    acc1 = images_dir / "acc1"
    acc2 = images_dir / "acc2"
    acc1.mkdir(parents=True)
    acc2.mkdir(parents=True)

    # Record manifest BEFORE downloads
    AssetManager.write_download_manifest(images_dir, [
        {"account": "acc1", "start": 1, "end": 3, "download_dir": str(acc1)},
        {"account": "acc2", "start": 4, "end": 6, "download_dir": str(acc2)},
    ])

    # Account 2 finishes FIRST (earlier mtime), with local names 001..003 representing prompts 4..6
    for i in (1, 2, 3):
        p = acc2 / f"{i:03d}.png"
        p.write_bytes(f"acc2_prompt_{i + 3}".encode())
        os.utime(p, (time.time() - 600, time.time() - 600))

    # Account 1 finishes LATER, and prompt #2 is MISSING
    (acc1 / "001.png").write_bytes(b"acc1_prompt_1")
    (acc1 / "003.png").write_bytes(b"acc1_prompt_3")

    res = AssetManager.bind_by_manifest(scenes, str(images_dir))
    bound = {s.scene_id: (Path(s.image_path).read_bytes().decode() if s.image_path else None) for s in res["scenes"]}
    assert bound["001"] == "acc1_prompt_1"
    assert bound["002"] is None, "Missing prompt #2 must NEVER be filled by next sequential image"
    assert bound["003"] == "acc1_prompt_3"
    assert bound["004"] == "acc2_prompt_4"
    assert bound["005"] == "acc2_prompt_5"
    assert bound["006"] == "acc2_prompt_6"
    assert res["missing_scene_ids"] == ["002"]
    assert res["missing_prompt_numbers"] == [2]

    # Duplicate prompt number inside manifest must raise ValueError visibly
    (acc1 / "004.png").write_bytes(b"wrong_range_dup")
    with pytest.raises(ValueError):
        AssetManager.bind_by_manifest(scenes, str(images_dir))


def test_fix4_partial_failure_not_completed_and_marker_kept(tmp_path):
    from app.ai.job_worker import CloudJobWorker
    from app.ai.schemas import JobCreateRequest
    from app.models.project import StoryProject

    proj_dir = tmp_path / "proj"
    proj_dir.mkdir()
    proj = StoryProject(name="t", project_dir=str(proj_dir))
    ProjectManager.mark_job_in_progress(proj, "job_test_4", "Stage 3: running", 50.0)
    marker = proj_dir / ".unfinished_job.json"
    assert marker.exists()

    req = JobCreateRequest(project_name="t", story_text="Hello world.", visual_style_id="century_old_photograph")
    from app.models.scene import StoryAnalysis
    worker = CloudJobWorker(
        base_url="",
        request=req,
        analysis=StoryAnalysis(story_summary="Test summary"),
        scenes_to_generate=[_sc(1, prompt="Good prompt"), _sc(2, prompt="")],
        project_dir=str(proj_dir),
    )
    worker.scenes_to_generate[1].generation_status = "error"

    emitted_responses = []
    worker.job_completed.connect(lambda r: emitted_responses.append(r))

    with patch("backend.pipeline.stage3_prompt_generation.Stage3PromptGeneration.execute", return_value=worker.scenes_to_generate), \
         patch("app.ai.job_worker.GroqInferenceEngine"), \
         patch("app.ai.job_worker.get_gemini_engine") as mock_gem:
        mock_gem.return_value.has_keys.return_value = False
        worker.run()

    assert len(emitted_responses) == 1
    resp = emitted_responses[0]
    assert resp.status == JobStatus.PARTIAL
    assert resp.status != JobStatus.COMPLETED
    assert resp.progress.progress_percentage < 100.0
    assert "002" in resp.progress.message
    assert marker.exists(), "Recovery marker must stay intact on partial/failed Stage 3"


def test_fix6_placeholder_qc_gate_fails_loudly(tmp_path):
    audio = tmp_path / "speech.mp3"
    audio.write_bytes(b"fake_audio")
    good_img = tmp_path / "001.png"
    good_img.write_bytes(b"img")
    ph_img = tmp_path / "placeholder_003.png"
    ph_img.write_bytes(b"ph")

    scenes = [
        _sc(1),
        _sc(2),
        _sc(3),
    ]
    scenes[0].image_path = str(good_img)
    scenes[1].image_path = None  # missing
    scenes[2].image_path = str(ph_img)  # placeholder

    qc = VideoRenderer.validate_assets_for_rendering(scenes, audio_path=str(audio))
    assert not qc["is_valid"]
    assert qc["missing_scene_ids"] == ["002", "003"]

    with pytest.raises(RuntimeError, match="002") as exc_info:
        VideoRenderer.render_video_sync(
            scenes=scenes,
            audio_path=str(audio),
            output_video_path=str(tmp_path / "out.mp4"),
            settings=VideoRenderSettings(),
        )
    assert "003" in str(exc_info.value)

    with pytest.raises(RuntimeError, match="002"):
        Stage4RenderingManager.render_video_local(
            scenes=scenes,
            audio_path=str(audio),
            output_video_path=str(tmp_path / "out2.mp4"),
            settings=VideoRenderSettings(),
        )

"""Verification tests for the 3-pass Visual Director Stage and all follow-up fixes."""
import json
from pathlib import Path

import pytest

from app.ai.schemas import JobCreateRequest
from app.core.narration_workflow import parse_visual_breakdown_text
from app.models.director_plan import ANIMATED_MODALITIES, DirectorPlan
from app.models.planning import StoryIntelligence
from app.models.presets import VisualStylePreset
from app.models.project import ProjectConfig
from app.models.timeline import NarrationData, WordTimestamp
from backend.api import router as api_router
from backend.inference.engine import MockInferenceEngine
from backend.pipeline.stage2_visual_storyboard import Stage2VisualStoryboard
from backend.pipeline.visual_director import (
    DirectorValidationError,
    VisualDirector,
    load_director_prompt,
    load_director_quotas,
    resolve_exact_modality_quotas,
    validate_director_plan,
)


def _sample_narration(word_count: int = 13) -> NarrationData:
    base = "A border closed overnight and trade vanished across the northern port immediately today".split()
    tokens = [base[i % len(base)] for i in range(word_count)]
    words = [
        WordTimestamp(word=w, start=round(i * 0.4, 2), end=round((i + 1) * 0.4, 2))
        for i, w in enumerate(tokens)
    ]
    return NarrationData(duration_seconds=words[-1].end, words=words)


def _valid_pass_responses():
    p1 = json.dumps({
        "beats": [
            {"start_word_idx": 0, "end_word_idx": 5, "content_brief": "Closed border checkpoint", "continuity_state": {"who": ["guard"], "where": "border", "when": "dawn"}},
            {"start_word_idx": 6, "end_word_idx": 12, "content_brief": "Empty northern port map", "continuity_state": {"who": [], "where": "northern port", "when": "dawn"}},
        ]
    })
    # For century_old_photograph, 2 visuals at ratio=0.5 -> 1 cinematic_scene + 1 tactical_map
    p2 = json.dumps({
        "hook_design": {"visual_id": "001", "strategy": "opening_tension", "rationale": "Establishes closure immediately"},
        "visuals": [
            {
                "visual_id": "001", "start_word_idx": 0, "end_word_idx": 5, "start_time": 0.0, "end_time": 2.4, "duration": 2.4,
                "modality": "cinematic_scene", "modality_rationale": "Physical border moment", "framing": "wide",
                "camera_motion": "static", "transition_in": "cut", "transition_out": "crossfade",
                "overlay_intent": "", "content_brief": "Closed border gate at dawn",
                "continuity_state": {"who": ["guard"], "where": "border", "when": "dawn"}, "setup_id": "setup_border_01", "is_hook": True,
                "narrator_cue": {"show": True, "side": "left", "pose": "present", "role": "presenting framed still"},
            },
            {
                "visual_id": "002", "start_word_idx": 6, "end_word_idx": 12, "start_time": 2.4, "end_time": 5.2, "duration": 2.8,
                "modality": "tactical_map", "modality_rationale": "Shows northern port closure", "framing": "overhead",
                "camera_motion": "static", "transition_in": "crossfade", "transition_out": "cut",
                "overlay_intent": "", "content_brief": "Map of halted shipping lanes",
                "continuity_state": {"who": [], "where": "northern port", "when": "dawn"}, "setup_id": "setup_map_02", "is_hook": False,
                "narrator_cue": {"show": False, "side": "right", "pose": "idle", "role": ""},
            },
        ],
    })
    return p1, p2


class _SeqMockEngine:
    def __init__(self, responses):
        self.responses = list(responses)
        self.idx = 0
        self.calls = 0

    def generate_text(self, prompt, system_prompt=None, temperature=None, max_tokens=None):
        self.calls += 1
        resp = self.responses[min(self.idx, len(self.responses) - 1)]
        self.idx += 1
        return resp


def test_director_prompt_exists_abstract_and_fails_loudly_if_missing(monkeypatch, tmp_path):
    prompt = load_director_prompt()
    assert len(prompt) > 200
    for forbidden in ("Temujin", "Genghis", "Henry VIII", "Zombie", "Italy", "Spain"):
        assert forbidden.lower() not in prompt.lower()

    monkeypatch.setattr("backend.pipeline.visual_director.PROMPT_FILE", tmp_path / "missing.txt")
    with pytest.raises(FileNotFoundError):
        load_director_prompt()


def test_user_storyboard_type_lines_are_honored_with_explicit_bypass_log(capsys):
    raw = (
        "Visual 1\nWords: Empires moved across the strait.\nVisual: Strait overview\nType: tactical_map\n\n"
        "Visual 2\nWords: Revenue grew 40 percent.\nVisual: Ledger jump\nType: data_counter\n\n"
        "Visual 3\nWords: The decree was signed.\nVisual: Signed paper\nType: historical_document\n"
    )
    items = parse_visual_breakdown_text(raw)
    assert len(items) == 3
    assert items[0]["visual_modality"] == "tactical_map"
    assert items[1]["visual_modality"] == "data_counter"
    assert items[2]["visual_modality"] == "historical_document"

    scenes = Stage2VisualStoryboard.execute(
        story_intelligence=StoryIntelligence(),
        narration=_sample_narration(12),
        user_visual_ideas=raw,
    )
    assert len(scenes) == 3
    out = capsys.readouterr().out
    assert "[DIRECTOR BYPASS]" in out


def test_director_repair_succeeds_and_persistent_failure_writes_failed_json(tmp_path):
    narr = _sample_narration()
    p1, valid_p2 = _valid_pass_responses()

    bad_p2 = json.loads(valid_p2)
    bad_p2["visuals"][1]["setup_id"] = "setup_border_01"   # duplicate setup_id
    bad_p2["visuals"][1]["modality"] = "historical_document"  # wrong per-modality quota (tactical_map expected)
    bad_p2["visuals"][0]["camera_motion"] = "zoom_in"      # violates century_old static

    # Case A: Repaired on round 1 -> writes director_plan.json only
    eng_ok = _SeqMockEngine([p1, json.dumps(bad_p2), valid_p2])
    plan = VisualDirector.create_plan(
        script_text=narr.transcript, narration=narr, story_intelligence=None,
        style_id="century_old_photograph", engine=eng_ok, animation_ratio=0.5,
        project_dir=tmp_path / "repaired",
    )
    assert plan.validation_passed
    assert plan.repair_rounds_used == 1
    assert (tmp_path / "repaired" / "director_plan.json").is_file()
    assert not (tmp_path / "repaired" / "director_plan.failed.json").is_file()

    # Case B: Fails all 3 repair rounds -> raises DirectorValidationError AND writes director_plan.failed.json (NOT director_plan.json)
    eng_fail = _SeqMockEngine([p1, json.dumps(bad_p2), json.dumps(bad_p2), json.dumps(bad_p2), json.dumps(bad_p2)])
    with pytest.raises(DirectorValidationError) as exc_info:
        VisualDirector.create_plan(
            script_text=narr.transcript, narration=narr, story_intelligence=None,
            style_id="century_old_photograph", engine=eng_fail, animation_ratio=0.5,
            project_dir=tmp_path / "failed",
        )
    assert (tmp_path / "failed" / "director_plan.failed.json").is_file()
    assert not (tmp_path / "failed" / "director_plan.json").is_file()
    assert any("duplicate setup_id" in v for v in exc_info.value.violations)
    assert any("Per-modality quota mismatch" in v for v in exc_info.value.violations)
    assert any("camera_motion='static'" in v for v in exc_info.value.violations)


def test_stage2_loads_and_honors_edited_director_plan_without_regenerating(tmp_path):
    narr = _sample_narration()
    p1, valid_p2 = _valid_pass_responses()
    pdir = tmp_path / "proj"

    # First run creates director_plan.json
    eng1 = _SeqMockEngine([p1, valid_p2])
    VisualDirector.create_plan(
        script_text=narr.transcript, narration=narr, story_intelligence=None,
        style_id="century_old_photograph", engine=eng1, animation_ratio=0.5,
        project_dir=pdir,
    )
    assert eng1.calls == 2

    # User edits director_plan.json
    plan_file = pdir / "director_plan.json"
    edited = json.loads(plan_file.read_text(encoding="utf-8"))
    edited["visuals"][0]["content_brief"] = "USER EDITED: Lantern-lit barrier at midnight"
    plan_file.write_text(json.dumps(edited, indent=2), encoding="utf-8")

    # Second Stage 2 run MUST load edited plan with ZERO LLM calls
    eng2 = _SeqMockEngine([])
    style = VisualStylePreset(id="century_old_photograph", name="Century Old", description="", system_instructions="")
    scenes = Stage2VisualStoryboard.execute(
        story_intelligence=StoryIntelligence(),
        narration=narr,
        story_text=narr.transcript,
        style_preset=style,
        engine=eng2,
        animation_ratio=0.5,
        project_dir=pdir,
    )
    assert eng2.calls == 0
    assert scenes[0].visual_description == "USER EDITED: Lantern-lit barrier at midnight"


def test_animation_ratio_zero_produces_zero_animated_visuals(tmp_path):
    narr = _sample_narration(40)
    style = VisualStylePreset(id="century_old_photograph", name="Century Old", description="", system_instructions="")
    scenes = Stage2VisualStoryboard.execute(
        story_intelligence=StoryIntelligence(),
        narration=narr,
        story_text=narr.transcript,
        style_preset=style,
        engine=MockInferenceEngine(),
        animation_ratio=0.0,
        project_dir=tmp_path / "zero_anim",
    )
    assert len(scenes) > 0
    assert all(s.visual_modality == "cinematic_scene" for s in scenes)
    saved = DirectorPlan.model_validate_json((tmp_path / "zero_anim" / "director_plan.json").read_text(encoding="utf-8"))
    assert saved.animation_ratio == 0.0
    assert saved.target_animated_count == 0


def test_long_script_1000_plus_words_chunks_pass1_and_pass2(tmp_path):
    narr = _sample_narration(1050)
    plan = VisualDirector.create_plan(
        script_text=narr.transcript,
        narration=narr,
        story_intelligence=StoryIntelligence(),
        style_id="century_old_photograph",
        engine=MockInferenceEngine(),
        animation_ratio=0.4,
        project_dir=tmp_path / "long_1050",
        chunk_word_limit=240,
    )
    assert plan.validation_passed
    assert plan.total_words == 1050
    assert sum(v.end_word_idx - v.start_word_idx + 1 for v in plan.visuals) == 1050
    setups = [v.setup_id for v in plan.visuals]
    assert len(setups) == len(set(setups))
    expected_targets = resolve_exact_modality_quotas(
        plan.total_visuals, 0.4, load_director_quotas("century_old_photograph")
    )
    assert plan.target_modality_counts == expected_targets
    for mod, exp_c in expected_targets.items():
        assert plan.modality_counts.get(mod, 0) == exp_c


def test_duration_validation_recomputes_from_word_timestamps():
    narr = _sample_narration(13)
    p1, valid_p2 = _valid_pass_responses()
    plan = VisualDirector.create_plan(
        script_text=narr.transcript, narration=narr, story_intelligence=None,
        style_id="century_old_photograph", engine=_SeqMockEngine([p1, valid_p2]),
        animation_ratio=0.5,
    )
    # Tamper duration by +0.03s (within old +-0.05s tolerance, MUST fail now!)
    plan.visuals[0].duration = round(plan.visuals[0].duration + 0.03, 3)
    words = [{"idx": i, "word": w.word, "start": w.start, "end": w.end} for i, w in enumerate(narr.words)]
    violations = validate_director_plan(plan, words, load_director_quotas("century_old_photograph"))
    assert any("disagrees with word-timestamp duration" in v for v in violations)


def test_get_inference_engine_fails_loudly_without_mock_fallback(monkeypatch):
    monkeypatch.delenv("VOXFORGE_ALLOW_MOCK_ENGINE", raising=False)
    monkeypatch.setattr(api_router, "_active_engine", None)

    def _boom(*args, **kwargs):
        raise ValueError("Missing GROQ_API_KEY")

    monkeypatch.setattr("backend.inference.engine.GroqInferenceEngine", _boom)
    with pytest.raises(RuntimeError, match="Refusing to silently fall back to MockInferenceEngine"):
        api_router.get_inference_engine()


def test_desktop_and_modal_entry_path_parity(tmp_path):
    """
    Compares the desktop entry path (JobCreateRequest -> ProjectConfig -> Stage2VisualStoryboard.execute)
    against Modal's exact Stage 2 config/call path (backend/modal_app.py:generate_assets_cpu).
    Full Modal @app.function container execution is not run in offline pytest because it requires
    the remote Modal cloud runtime and Volume; this asserts exact equivalence across both local
    entry-path configurations with identical inputs and animation_ratio=None (style default).
    """
    narr = _sample_narration(40)
    style = VisualStylePreset(id="century_old_photograph", name="Century Old", description="", system_instructions="")
    si = StoryIntelligence()

    # Desktop entry path (job_worker.py)
    req = JobCreateRequest(
        project_name="ParityTest",
        story_text=narr.transcript,
        visual_style_id="century_old_photograph",
        animation_ratio=None,
    )
    desktop_cfg = req.to_project_config() if hasattr(req, "to_project_config") else ProjectConfig(
        subject_id=req.subject_id,
        visual_style_id=req.visual_style_id,
        animation_ratio=req.animation_ratio,
        language=req.language,
    )
    desktop_scenes = Stage2VisualStoryboard.execute(
        story_intelligence=si,
        narration=narr,
        story_text=req.story_text,
        style_preset=style,
        config=desktop_cfg,
        engine=MockInferenceEngine(),
        animation_ratio=desktop_cfg.animation_ratio,
        language=desktop_cfg.language,
        project_dir=tmp_path / "desktop",
    )

    # Modal entry path (backend/modal_app.py:generate_assets_cpu)
    modal_cfg = ProjectConfig(
        subject_id="history",
        visual_style_id="century_old_photograph",
        animation_ratio=None,
        language="en",
    )
    modal_scenes = Stage2VisualStoryboard.execute(
        story_intelligence=si,
        narration=narr,
        story_text=narr.transcript,
        style_preset=style,
        config=modal_cfg,
        engine=MockInferenceEngine(),
        animation_ratio=None,
        language="en",
        project_dir=tmp_path / "modal",
    )

    assert len(desktop_scenes) == len(modal_scenes)
    for d, m in zip(desktop_scenes, modal_scenes):
        assert (d.scene_id, d.start_word_index, d.end_word_index, d.duration, d.visual_modality) == (
            m.scene_id, m.start_word_index, m.end_word_index, m.duration, m.visual_modality
        )

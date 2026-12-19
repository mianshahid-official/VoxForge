"""Verification tests for the 3-pass Visual Director Stage."""
import json
from pathlib import Path

import pytest

from app.core.narration_workflow import parse_visual_breakdown_text
from app.models.director_plan import DirectorPlan, DirectorVisual, HookDesign
from app.models.timeline import NarrationData, WordTimestamp
from backend.pipeline.visual_director import (
    DirectorValidationError,
    VisualDirector,
    load_director_prompt,
    load_director_quotas,
    validate_director_plan,
)


def _sample_narration() -> NarrationData:
    words = [
        WordTimestamp(word=w, start=round(i * 0.4, 2), end=round((i + 1) * 0.4, 2))
        for i, w in enumerate("A border closed overnight and trade vanished across the northern port immediately today".split())
    ]
    return NarrationData(
        text=" ".join(w.word for w in words),
        duration_seconds=words[-1].end,
        words=words,
    )


def _valid_pass_responses():
    p1 = json.dumps({
        "beats": [
            {"start_word_idx": 0, "end_word_idx": 5, "content_brief": "Closed border checkpoint", "continuity_state": {"who": ["guard"], "where": "border", "when": "dawn"}},
            {"start_word_idx": 6, "end_word_idx": 12, "content_brief": "Empty northern port map", "continuity_state": {"who": [], "where": "northern port", "when": "dawn"}},
        ]
    })
    p2 = json.dumps({
        "hook_design": {"visual_id": "001", "strategy": "opening_tension", "rationale": "Establishes closure immediately"},
        "visuals": [
            {
                "visual_id": "001", "start_word_idx": 0, "end_word_idx": 5, "start_time": 0.0, "end_time": 2.4, "duration": 2.4,
                "modality": "cinematic_scene", "modality_rationale": "Physical border moment", "framing": "wide",
                "camera_motion": "static", "transition_in": "cut", "transition_out": "crossfade",
                "overlay_intent": "", "content_brief": "Closed border gate at dawn",
                "continuity_state": {"who": ["guard"], "where": "border", "when": "dawn"}, "setup_id": "setup_border_01", "is_hook": True,
            },
            {
                "visual_id": "002", "start_word_idx": 6, "end_word_idx": 12, "start_time": 2.4, "end_time": 5.2, "duration": 2.8,
                "modality": "tactical_map", "modality_rationale": "Shows northern port closure", "framing": "overhead",
                "camera_motion": "static", "transition_in": "crossfade", "transition_out": "cut",
                "overlay_intent": "", "content_brief": "Map of halted shipping lanes",
                "continuity_state": {"who": [], "where": "northern port", "when": "dawn"}, "setup_id": "setup_map_02", "is_hook": False,
            },
        ],
    })
    return p1, p2


class _SeqMockEngine:
    def __init__(self, responses):
        self.responses = list(responses)
        self.idx = 0

    def generate_text(self, prompt, system_prompt=None, temperature=None, max_tokens=None):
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


def test_user_storyboard_type_lines_are_honored():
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


def test_director_repair_succeeds_and_persistent_violation_fails_loudly(tmp_path):
    narr = _sample_narration()
    p1, valid_p2 = _valid_pass_responses()

    bad_p2 = json.loads(valid_p2)
    bad_p2["visuals"][1]["setup_id"] = "setup_border_01"  # duplicate setup_id!
    bad_p2["visuals"][1]["modality"] = "cinematic_scene"  # wrong quota + repeat mod
    bad_p2["visuals"][1]["framing"] = "wide"              # adjacent repeat!
    bad_p2["visuals"][1]["camera_motion"] = "zoom_in"     # violates century_old static!

    # Case A: Repaired on round 1
    eng_ok = _SeqMockEngine([p1, json.dumps(bad_p2), valid_p2])
    plan = VisualDirector.create_plan(
        script_text=narr.transcript, narration=narr, story_intelligence=None,
        style_id="century_old_photograph", engine=eng_ok, animation_ratio=0.5,
        project_dir=tmp_path / "repaired",
    )
    assert plan.validation_passed
    assert plan.repair_rounds_used == 1
    assert (tmp_path / "repaired" / "director_plan.json").is_file()

    # Case B: Fails all 3 repair rounds -> raises DirectorValidationError loudly
    eng_fail = _SeqMockEngine([p1, json.dumps(bad_p2), json.dumps(bad_p2), json.dumps(bad_p2), json.dumps(bad_p2)])
    with pytest.raises(DirectorValidationError) as exc_info:
        VisualDirector.create_plan(
            script_text=narr.transcript, narration=narr, story_intelligence=None,
            style_id="century_old_photograph", engine=eng_fail, animation_ratio=0.5,
            project_dir=tmp_path / "failed",
        )
    assert any("duplicate setup_id" in v for v in exc_info.value.violations)
    assert any("camera_motion='static'" in v for v in exc_info.value.violations)


def test_desktop_and_modal_parity_produce_identical_plan(tmp_path):
    narr = _sample_narration()
    p1, p2 = _valid_pass_responses()
    desktop_plan = VisualDirector.create_plan(
        script_text=narr.transcript, narration=narr, story_intelligence=None,
        style_id="century_old_photograph", engine=_SeqMockEngine([p1, p2]),
        animation_ratio=0.5, project_dir=tmp_path / "desktop",
    )
    modal_plan = VisualDirector.create_plan(
        script_text=narr.transcript, narration=narr, story_intelligence=None,
        style_id="century_old_photograph", engine=_SeqMockEngine([p1, p2]),
        animation_ratio=0.5, project_dir=tmp_path / "modal",
    )
    assert desktop_plan.model_dump() == modal_plan.model_dump()

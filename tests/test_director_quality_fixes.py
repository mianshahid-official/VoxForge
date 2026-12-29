"""Unit tests for permanent script-agnostic Director & Narration quality fixes."""
import json

from app.core.map_engine import MapEngine
from app.core.narration_workflow import align_whisper_words_to_script
from app.models.director_plan import DirectorPlan, DirectorVisual, HookDesign
from app.models.timeline import NarrationData, WordTimestamp
from backend.pipeline.visual_director import (
    VisualDirector,
    _is_duplicate_brief,
    _scrub_forbidden_style_terms,
    load_director_prompt,
    load_director_quotas,
)


def test_script_to_whisper_alignment_fixes_phonetic_typos_and_spaced_numbers():
    words = [
        WordTimestamp(word="bulgers", start=0.0, end=0.5),
        WordTimestamp(word="and", start=0.5, end=0.7),
        WordTimestamp(word="Menmed", start=0.7, end=1.2),
        WordTimestamp(word="sent", start=1.2, end=1.5),
        WordTimestamp(word="7", start=1.5, end=1.7),
        WordTimestamp(word=",000", start=1.7, end=2.0),
        WordTimestamp(word="sales", start=2.0, end=2.4),
        WordTimestamp(word="to", start=2.4, end=2.6),
        WordTimestamp(word="Hajiya", start=2.6, end=3.0),
        WordTimestamp(word="Sophia.", start=3.0, end=3.5),
    ]
    narr = NarrationData(duration_seconds=3.5, words=words)
    clean = align_whisper_words_to_script(
        narr,
        "Bulgars and Mehmed sent 7,000 sails to Hagia Sophia.",
    )
    assert clean.transcript == "Bulgars and Mehmed sent 7,000 sails to Hagia Sophia."
    assert clean.words[0].start == 0.0
    assert clean.words[-1].end == 3.5


def test_macro_geography_capability_gate():
    # Valid macro geography
    assert MapEngine.is_macro_geography_scene("Ottoman expansion across Anatolia and the Balkans")
    assert MapEngine.is_macro_geography_scene("Distance between France and England", map_focus=["France", "England"])
    assert MapEngine.is_macro_geography_scene("Trade route connecting two capitals", route_endpoints=["Venice", "Rome"])

    # Invalid city/ditch/date/breach beats that must NOT become country-blob maps
    assert not MapEngine.is_macro_geography_scene("tactical map overlay showing the deep, wide ditch")
    assert not MapEngine.is_macro_geography_scene("tactical map highlighting the third week of May")
    assert not MapEngine.is_macro_geography_scene("tactical map highlighting the breach in the wall")
    assert not MapEngine.is_macro_geography_scene("lack of incoming relief ships")


def test_style_forbidden_word_scrubber():
    out = _scrub_forbidden_style_terms(
        "A stickadox diagram showing the chain line",
        allowed_modalities=["cinematic_scene", "tactical_map", "historical_document"],
        style_id="century_old_photograph",
    )
    assert "stickadox" not in out.lower()
    assert "archival diagram" in out.lower()


def test_duplicate_detection_and_single_batched_llm_rewrite():
    assert _is_duplicate_brief(
        "Weary Constantine XI looking over a map of the city defenses.",
        "Weary Constantine XI looking over a map of the city defenses.",
    )
    assert not _is_duplicate_brief(
        "Wide shot of Ottoman tents stretching across the plain.",
        "Close-up of a bronze cannon barrel being cooled with wet cloths.",
    )

    class _MockRewriteEngine:
        def __init__(self):
            self.calls = 0

        def generate_text(self, prompt, system_prompt=None, **kw):
            self.calls += 1
            assert "DUPLICATE PAIRS TO FIX (1)" in prompt
            return json.dumps({
                "rewrites": [{
                    "visual_id": "002",
                    "modality": "cinematic_scene",
                    "framing": "close_up",
                    "content_brief": "Close-up of the emperor's fingers tracing a crumbling wall section on a parchment map.",
                }]
            })

    plan = DirectorPlan(
        style_id="century_old_photograph",
        animation_ratio=0.0,
        total_visuals=2,
        total_words=10,
        total_duration=6.0,
        hook_design=HookDesign(visual_id="001"),
        visuals=[
            DirectorVisual(
                visual_id="001", start_word_idx=0, end_word_idx=4, start_time=0.0, end_time=3.0, duration=3.0,
                narration_text="Inside, the emperor had men", modality="cinematic_scene", framing="wide",
                content_brief="Weary emperor looking over a map of city defenses.", setup_id="s1",
            ),
            DirectorVisual(
                visual_id="002", start_word_idx=5, end_word_idx=9, start_time=3.0, end_time=6.0, duration=3.0,
                narration_text="to defend twenty kilometers.", modality="cinematic_scene", framing="wide",
                content_brief="Weary emperor looking over a map of city defenses.", setup_id="s2",
            ),
        ],
    )
    eng = _MockRewriteEngine()
    fixed = VisualDirector._rewrite_duplicate_shots_with_llm(
        system_prompt=load_director_prompt(),
        plan=plan,
        bible_json="{}",
        quotas=load_director_quotas("century_old_photograph"),
        style_id="century_old_photograph",
        engine=eng,
    )
    assert eng.calls == 1
    assert not _is_duplicate_brief(fixed.visuals[0].content_brief, fixed.visuals[1].content_brief)
    assert fixed.visuals[1].framing == "close_up"

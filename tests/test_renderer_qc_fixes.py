"""Unit & QC verification tests for the 8 renderer/map/subtitle/narrator fixes."""
import re
from pathlib import Path

import pytest

from app.core.audio_trimmer import find_silence_trims
from app.core.card_data_qc import (
    compute_percent_drop,
    format_number_with_units,
    validate_and_fix_card_data,
)
from app.core.map_engine import MapEngine
from app.core.render_qc import (
    check_no_consecutive_asset_reuse,
    check_shot_duration_compliance,
)
from app.core.subtitle_engine import SubtitleEngine
from app.models.director_plan import DirectorPlan, DirectorVisual, HookDesign, NarratorCue
from app.models.scene import VisualScene
from app.models.timeline import NarrationData, WordTimestamp
from app.models.video_config import SubtitleConfig
from backend.pipeline.visual_director import load_director_quotas, validate_director_plan


def test_fix1_narrator_cue_validation_quota_gap_and_hook():
    words = [
        {"idx": i, "word": f"w{i}", "start": round(i * 0.5, 2), "end": round((i + 1) * 0.5, 2)}
        for i in range(24)
    ]
    visuals = []
    framings = ["wide", "medium", "close_up", "aerial"]
    # 6 visuals, 4s each (24 words total)
    for i in range(6):
        s_i = i * 4
        e_i = s_i + 3
        visuals.append(DirectorVisual(
            visual_id=f"{i+1:03d}",
            start_word_idx=s_i,
            end_word_idx=e_i,
            start_time=words[s_i]["start"],
            end_time=words[e_i]["end"],
            duration=round(words[e_i]["end"] - words[s_i]["start"], 3),
            modality="cinematic_scene" if i % 2 == 0 else ("tactical_map" if i == 1 else ("historical_document" if i == 3 else "data_counter")),
            framing=framings[i % len(framings)],
            camera_motion="static",
            transition_in="cut",
            setup_id=f"u_{i+1}",
            is_hook=(i == 0),
            narrator_cue=NarratorCue(show=(i in (0, 3)), side="left" if i == 0 else "right", pose="present", role="presenting"),
        ))
    # 2/6 = 33.3% narrator coverage, hook=True, max gap=2 <= 3
    plan = DirectorPlan(
        style_id="century_old_photograph",
        animation_ratio=0.5,
        total_visuals=6,
        total_words=24,
        total_duration=12.0,
        target_animated_count=3,
        target_still_count=3,
        target_modality_counts={"cinematic_scene": 3, "tactical_map": 1, "historical_document": 1, "data_counter": 1},
        hook_design=HookDesign(visual_id="001", strategy="open", rationale="ok"),
        visuals=visuals,
    )
    quotas = dict(load_director_quotas("century_old_photograph"))
    quotas.update({"narrator_enabled": True, "narrator_min_ratio": 0.30, "narrator_max_ratio": 0.40, "narrator_max_gap": 3})
    errs = validate_director_plan(plan, words, quotas, enforce_exact_quota=True)
    assert errs == [], f"Unexpected errors: {errs}"

    # Remove narrator from hook -> MUST fail loudly
    plan.visuals[0].narrator_cue.show = False
    errs2 = validate_director_plan(plan, words, quotas, enforce_exact_quota=True)
    assert any("opening hook must have narrator_cue.show=True" in e for e in errs2)
    assert any("Narrator quota mismatch" in e for e in errs2)


def test_fix2_map_title_sanitization_labels_period_and_wrong_continent():
    sc = VisualScene(
        scene_id="034",
        start=120.0,
        end=124.0,
        duration=4.0,
        narration_excerpt="The rival lines raced across Utah toward Promontory Summit.",
        visual_subject="Tactical Map Overlay Displaying Utah Race",
        visual_modality="tactical_map",
        map_focus=["Promontory Summit", "Utah"],
        era_year=1869,
    )
    assert MapEngine.sanitize_map_title("TACTICAL MAP OVERLAY DISPLAYING UTAH RACE", sc) == "UTAH RACE"
    assert MapEngine.format_map_label("FEROCIOUS COMPETITION ACROSS CHEYENNE", max_len=16) == "FEROCIOUS"

    filtered = MapEngine.filter_period_labels(
        ["Omaha", "I-80", "Interstate 680", "Las Vegas", "Phoenix", "Utah"],
        era_year=1865,
        map_focus=["Omaha", "Utah"],
    )
    assert "Omaha" in filtered
    assert "Utah" in filtered
    assert "I-80" not in filtered
    assert "Interstate 680" not in filtered
    assert "Las Vegas" not in filtered
    assert "Phoenix" not in filtered

    # Wrong continent (Norway/Oslo for Utah narration) MUST raise loudly
    with pytest.raises(ValueError, match="scene '034'"):
        MapEngine.validate_map_spec_geography(
            {"engine": "mapcast", "highlights": [{"country": "Norway"}]},
            sc,
        )


def test_fix3_subtitle_sync_all_visuals_and_number_protection(tmp_path):
    # Includes split number '18' + ',000' + 'miles', and an animated map/card scene
    words = [
        WordTimestamp(word="In", start=0.0, end=0.2),
        WordTimestamp(word="1862,", start=0.2, end=0.6),
        WordTimestamp(word="sailing", start=0.6, end=1.0),
        WordTimestamp(word="18", start=1.0, end=1.2),
        WordTimestamp(word=",000", start=1.2, end=1.5),
        WordTimestamp(word="miles", start=1.5, end=1.9),
        WordTimestamp(word="took", start=2.8, end=3.1),
        WordTimestamp(word="months.", start=3.1, end=3.6),
    ]
    narr = NarrationData(duration_seconds=4.0, words=words)
    # Scene 1 is a tactical_map (subtitles MUST STILL render unless show_subtitles=False)
    scenes = [
        VisualScene(scene_id="001", start=0.0, end=2.2, duration=2.2, visual_subject="Map", visual_modality="tactical_map", show_subtitles=True),
        VisualScene(scene_id="002", start=2.2, end=4.0, duration=1.8, visual_subject="Card", visual_modality="data_counter", show_subtitles=True),
    ]
    ass_path = tmp_path / "subs.ass"
    SubtitleEngine.generate_ass_subtitles(
        narr,
        str(ass_path),
        config=SubtitleConfig(is_karaoke=False),
        words_per_line=4,
        scenes=scenes,
    )
    text = ass_path.read_text(encoding="utf-8")
    # Number never split: '18,000 miles' stays together in one Dialogue line
    assert "18,000 miles" in text
    assert ",000" not in re.sub(r"18,000", "", text)
    # Card scene (2.8s-3.6s) MUST have subtitles
    assert "took months." in text

    # Every Dialogue event ends within 0.30s of its final word
    def _parse_ass_sec(ts: str) -> float:
        h, m, s = ts.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)

    dialogues = [ln for ln in text.splitlines() if ln.startswith("Dialogue:")]
    assert len(dialogues) >= 2
    last_end = _parse_ass_sec(dialogues[-1].split(",")[2])
    assert last_end <= 3.6 + 0.30 + 0.01


def test_fix5_no_transition_out_dead_field():
    assert "transition_out" not in DirectorVisual.model_fields
    assert "transition_out" not in VisualScene.model_fields


def test_fix6_silence_trimming_caps_gaps():
    words = [
        WordTimestamp(word="First", start=0.0, end=0.5),
        WordTimestamp(word="sentence.", start=0.5, end=1.0),
        WordTimestamp(word="Second", start=2.2, end=2.6),  # 1.2s paragraph silence
        WordTimestamp(word="sentence.", start=2.6, end=3.1),
    ]
    narr = NarrationData(duration_seconds=3.2, words=words)
    segs = find_silence_trims(narr, max_gap=0.35)
    assert len(segs) == 2
    # Gap between segments trimmed from 1.2s down to 0.35s
    assert round(segs[1][0] - segs[0][1], 2) == 0.85


def test_fix7_card_data_exact_arithmetic_and_stray_badge_removal():
    assert compute_percent_drop(100000, 18400) == 81.6
    assert format_number_with_units(44200000, unit="acres") == "44,200,000 acres"
    fixed = validate_and_fix_card_data({
        "start_value": 100000,
        "end_value": 18400,
        "prefix": "$",
        "badge": "0",
    })
    assert fixed["percent_drop"] == 81.6
    assert fixed["computed_label"] == "-81.6%"
    assert fixed["formatted_start"] == "$100,000"
    assert fixed["formatted_end"] == "$18,400"
    assert "badge" not in fixed  # stray pink '0' badge removed


def test_fix8_consecutive_asset_reuse_and_duration_compliance(tmp_path):
    f1 = tmp_path / "img1.jpg"
    f2 = tmp_path / "img2.jpg"
    f1.write_bytes(b"a")
    f2.write_bytes(b"b")
    sc1 = VisualScene(scene_id="001", start=0.0, end=3.0, duration=3.0, visual_subject="s1", image_path=str(f1))
    sc2 = VisualScene(scene_id="002", start=3.0, end=6.0, duration=3.0, visual_subject="s2", image_path=str(f1))
    sc3 = VisualScene(scene_id="003", start=6.0, end=9.0, duration=3.0, visual_subject="s3", image_path=str(f2))
    errs = check_no_consecutive_asset_reuse([sc1, sc2, sc3])
    assert len(errs) == 1
    assert "001" in errs[0] and "002" in errs[0]
    assert check_shot_duration_compliance("001", 3.0, 3.15, tolerance=0.2)
    assert not check_shot_duration_compliance("001", 3.0, 3.5, tolerance=0.2)


def test_stage4_bind_images_skips_animated_scenes(tmp_path):
    from backend.pipeline.stage4_rendering import Stage4RenderingManager

    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    (img_dir / "001.jpg").write_bytes(b"img1")
    (img_dir / "002.jpg").write_bytes(b"img2")

    s1 = VisualScene(scene_id="001", start=0.0, end=3.0, duration=3.0, visual_subject="Map", visual_modality="tactical_map")
    s2 = VisualScene(scene_id="002", start=3.0, end=6.0, duration=3.0, visual_subject="Still A", visual_modality="cinematic_scene")
    s3 = VisualScene(scene_id="003", start=6.0, end=9.0, duration=3.0, visual_subject="Card", visual_modality="data_counter")
    s4 = VisualScene(scene_id="004", start=9.0, end=12.0, duration=3.0, visual_subject="Still B", visual_modality="cinematic_scene")

    res = Stage4RenderingManager.bind_images_from_directory([s1, s2, s3, s4], str(img_dir))
    assert res["assigned"] == 2
    assert res["missing"] == 0
    assert s1.image_path is None
    assert s3.image_path is None
    assert s2.image_path.endswith("001.jpg")
    assert s4.image_path.endswith("002.jpg")


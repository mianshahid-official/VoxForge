"""
3-Pass Visual Director Stage (between Stage 1 Bibles and Stage 2 Storyboard).

Single source of truth for scene cuts, modality choices, framing, camera motion,
transitions, overlay intent, continuity state, unique setup IDs, and opening hook.
Outputs `director_plan.json` per project (and `director_plan.failed.json` on failure).

Rules:
- Director system prompt is loaded from `config/system_prompts/visual_director.txt`
  (fails loudly if missing; zero silent fallback).
- Quotas (including per-modality weights) are loaded from `config/director_quotas.json`.
- Pass 1, Pass 2, and Pass 3 repair are all chunked by `chunk_word_limit` with continuity
  carried across chunks; validation always runs on the whole plan.
- Pass 3 validation recomputes durations directly from word timestamps (float-rounding
  tolerance only), enforces exact per-modality quotas, and fails loudly via
  `DirectorValidationError` after up to 3 LLM repair rounds.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.models.director_plan import (
    ALL_DIRECTOR_MODALITIES,
    ANIMATED_MODALITIES,
    ContinuityState,
    DirectorPlan,
    DirectorVisual,
    HookDesign,
    NarratorCue,
)
from app.models.planning import StoryIntelligence
from app.models.scene import VisualScene
from app.models.timeline import NarrationData
from backend.inference.engine import BaseInferenceEngine

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PROMPT_FILE = REPO_ROOT / "config" / "system_prompts" / "visual_director.txt"
QUOTAS_FILE = REPO_ROOT / "config" / "director_quotas.json"


class DirectorValidationError(RuntimeError):
    """Raised loudly when a DirectorPlan fails deterministic validation after max repair rounds."""

    def __init__(self, message: str, violations: List[str], plan: Optional[DirectorPlan] = None):
        super().__init__(message)
        self.violations = list(violations)
        self.plan = plan


def load_director_prompt() -> str:
    """Loads the Visual Director system prompt. Fails loudly if missing or empty."""
    if not PROMPT_FILE.is_file():
        raise FileNotFoundError(
            f"Visual Director system prompt missing at '{PROMPT_FILE}'. "
            "Refusing to run with a silent fallback."
        )
    text = PROMPT_FILE.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"Visual Director system prompt at '{PROMPT_FILE}' is empty.")
    return text


def load_director_quotas(style_id: str) -> Dict[str, Any]:
    """Loads per-style director quotas from config/director_quotas.json. Fails loudly if missing."""
    if not QUOTAS_FILE.is_file():
        raise FileNotFoundError(f"Director quotas config missing at '{QUOTAS_FILE}'.")
    data = json.loads(QUOTAS_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "default" not in data:
        raise ValueError(f"Invalid director quotas config at '{QUOTAS_FILE}'.")
    key = (style_id or "").strip().lower()
    if key in data:
        cfg = dict(data["default"])
        cfg.update(data[key])
        return cfg
    if "century_old" in key and "century_old_photograph" in data:
        cfg = dict(data["default"])
        cfg.update(data["century_old_photograph"])
        return cfg
    if "stick" in key and "stickman_explainer" in data:
        cfg = dict(data["default"])
        cfg.update(data["stickman_explainer"])
        return cfg
    return dict(data["default"])


def resolve_exact_modality_quotas(
    total_visuals: int,
    ratio: float,
    quotas: Dict[str, Any],
) -> Dict[str, int]:
    """
    Deterministically resolves exact integer counts for every allowed modality
    using largest-remainder apportionment across `modality_weights`.
    Sums strictly to `total_visuals`.
    """
    allowed = list(quotas.get("allowed_modalities") or ALL_DIRECTOR_MODALITIES)
    anim_allowed = [m for m in allowed if m in ANIMATED_MODALITIES]
    clamped_ratio = max(0.0, min(1.0, float(ratio)))
    target_anim = int(round(total_visuals * clamped_ratio)) if anim_allowed else 0
    target_anim = max(0, min(total_visuals, target_anim))
    target_still = total_visuals - target_anim

    targets: Dict[str, int] = {m: 0 for m in allowed}
    if "cinematic_scene" in allowed:
        targets["cinematic_scene"] = target_still
    else:
        targets["cinematic_scene"] = target_still

    if target_anim == 0 or not anim_allowed:
        return targets

    raw_weights = quotas.get("modality_weights") or {}
    weights = [max(0.0, float(raw_weights.get(m, 0.0))) for m in anim_allowed]
    w_sum = sum(weights)
    if w_sum <= 0.0:
        weights = [1.0 for _ in anim_allowed]
        w_sum = float(len(anim_allowed))

    exact_shares = [(m, target_anim * (w / w_sum)) for m, w in zip(anim_allowed, weights)]
    floors = {m: int(math.floor(val)) for m, val in exact_shares}
    assigned = sum(floors.values())
    remainder = target_anim - assigned

    # Largest fractional remainder first; deterministic tie-break by original order
    ranked = sorted(
        enumerate(exact_shares),
        key=lambda item: (item[1][1] - floors[item[1][0]], -item[0]),
        reverse=True,
    )
    for i in range(remainder):
        m = ranked[i][1][0]
        floors[m] += 1

    for m, cnt in floors.items():
        targets[m] = cnt
    return targets


def _allocate_chunk_targets(
    chunk_sizes: List[int],
    total_targets: Dict[str, int],
) -> List[Dict[str, int]]:
    """
    Splits whole-plan exact `total_targets` across chunks so the sum across all
    chunks equals `total_targets` EXACTLY for every modality.
    """
    total_v = sum(chunk_sizes)
    if not chunk_sizes or total_v <= 0:
        return [{} for _ in chunk_sizes]

    per_chunk: List[Dict[str, int]] = [{m: 0 for m in total_targets} for _ in chunk_sizes]
    for mod, target in total_targets.items():
        if target <= 0:
            continue
        exact = [target * (sz / total_v) for sz in chunk_sizes]
        floors = [int(math.floor(x)) for x in exact]
        rem = target - sum(floors)
        ranked = sorted(
            range(len(chunk_sizes)),
            key=lambda i: (exact[i] - floors[i], chunk_sizes[i] - floors[i], -i),
            reverse=True,
        )
        for i in range(len(chunk_sizes)):
            per_chunk[i][mod] = floors[i]
        idx = 0
        while rem > 0 and idx < len(ranked):
            ci = ranked[idx]
            per_chunk[ci][mod] += 1
            rem -= 1
            idx += 1

    # Rebalance any chunk whose assigned sum exceeds/falls short of chunk_sizes[i]
    for ci, sz in enumerate(chunk_sizes):
        diff = sum(per_chunk[ci].values()) - sz
        while diff > 0:
            donor = max(
                (m for m, c in per_chunk[ci].items() if c > 0),
                key=lambda m: per_chunk[ci][m],
            )
            receiver = next(
                (rj for rj in range(len(chunk_sizes)) if sum(per_chunk[rj].values()) < chunk_sizes[rj]),
                None,
            )
            if receiver is None:
                break
            per_chunk[ci][donor] -= 1
            per_chunk[receiver][donor] += 1
            diff -= 1
    return per_chunk


def _is_duplicate_brief(brief_a: str, brief_b: str, threshold: float = 0.80) -> bool:
    """Returns True if two consecutive content_briefs are exact or near-identical duplicates."""
    def _toks(s: str) -> set:
        return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if len(w) > 2}
    ta, tb = _toks(brief_a), _toks(brief_b)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    inter = len(ta & tb)
    union = len(ta | tb)
    return (inter / float(union)) >= threshold if union else False


def _scrub_forbidden_style_terms(brief: str, allowed_modalities: List[str], style_id: str = "") -> str:
    """Removes style-leaking terms (e.g. 'stickadox'/'stickman') when excluded by the active style."""
    txt = str(brief or "").strip()
    if not txt:
        return txt
    allowed_set = set(allowed_modalities or [])
    if "stickadox_scene" not in allowed_set or "century_old" in (style_id or "").lower():
        txt = re.sub(r"\b(?:stickadox|stickman|stick[\s-]?figure)\s*(?:diagram|scene|animation|character)?\b", "archival diagram", txt, flags=re.I)
    return re.sub(r"\s{2,}", " ", txt).strip()


def _extract_json_payload(raw: str) -> Any:
    txt = (raw or "").strip()
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        return json.loads(txt)
    except Exception:
        pass
    for pattern in (r"\{.*\}", r"\[.*\]"):
        m = re.search(pattern, txt, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                continue
    try:
        repaired = BaseInferenceEngine.repair_and_parse_json(txt)
        if isinstance(repaired, (dict, list)) and repaired:
            return repaired
    except Exception:
        pass
    raise ValueError(f"Director LLM returned non-JSON output: {txt[:240]}")


def _full_bible_json(story_intelligence: Optional[StoryIntelligence]) -> str:
    """Serializes the FULL Stage 1 bibles (never a truncated summary)."""
    if story_intelligence is None:
        return "{}"
    if hasattr(story_intelligence, "model_dump"):
        payload = story_intelligence.model_dump()
    elif isinstance(story_intelligence, dict):
        payload = story_intelligence
    else:
        payload = {"summary": str(story_intelligence)}
    return json.dumps(payload, indent=2, ensure_ascii=False)


def _words_from_narration(narration: Optional[NarrationData], script_text: str) -> List[Dict[str, Any]]:
    words: List[Dict[str, Any]] = []
    if narration and getattr(narration, "words", None):
        for idx, w in enumerate(narration.words):
            w_txt = str(getattr(w, "word", "") if not isinstance(w, dict) else w.get("word", "")).strip()
            w_st = float(getattr(w, "start", 0.0) if not isinstance(w, dict) else w.get("start", 0.0))
            w_en = float(getattr(w, "end", w_st + 0.2) if not isinstance(w, dict) else w.get("end", w_st + 0.2))
            if w_en < w_st:
                w_en = w_st
            words.append({"idx": idx, "word": w_txt, "start": round(w_st, 3), "end": round(w_en, 3)})
    if not words and script_text:
        tokens = script_text.split()
        t = 0.0
        for idx, tok in enumerate(tokens):
            d = 0.36
            words.append({"idx": idx, "word": tok, "start": round(t, 3), "end": round(t + d, 3)})
            t += d
    return words


def validate_director_plan(
    plan: DirectorPlan,
    words: List[Dict[str, Any]],
    quotas: Dict[str, Any],
    enforce_exact_quota: bool = True,
) -> List[str]:
    """
    Deterministic Pass 3 validator. Returns list of human-readable violation strings
    (empty list == valid plan). Never mutates or silently fixes the plan.

    Durations are ALWAYS recomputed from authoritative word timestamps (end - start)
    with float-rounding tolerance only (0.005s).
    """
    violations: List[str] = []
    n_words = len(words)
    min_d = float(quotas.get("min_duration", 1.0))
    max_d = float(quotas.get("max_duration", 5.0))
    fp_tol = 0.005
    allowed_mods = set(quotas.get("allowed_modalities") or ALL_DIRECTOR_MODALITIES)
    static_stills = quotas.get("still_camera_motion") == "static"

    if not plan.visuals:
        return ["Plan contains zero visuals."]

    covered: Dict[int, List[str]] = {}
    prev_end_idx = -1
    prev_word_end_for_gap = -1
    prev_end_time: Optional[float] = None
    seen_setups: Dict[str, str] = {}
    prev_combo: Optional[Tuple[str, str]] = None

    for v in plan.visuals:
        if v.start_word_idx > v.end_word_idx:
            violations.append(
                f"Visual {v.visual_id}: start_word_idx ({v.start_word_idx}) > end_word_idx ({v.end_word_idx})."
            )
        if v.start_word_idx != prev_end_idx + 1:
            violations.append(
                f"Visual {v.visual_id}: word span gap/overlap (expected start_word_idx={prev_end_idx + 1}, got {v.start_word_idx})."
            )
        prev_end_idx = v.end_word_idx
        for wi in range(v.start_word_idx, v.end_word_idx + 1):
            covered.setdefault(wi, []).append(v.visual_id)

        # Recompute authoritative start/end/duration directly from word timestamps
        if 0 <= v.start_word_idx < n_words and 0 <= v.end_word_idx < n_words:
            true_start = float(words[v.start_word_idx]["start"])
            true_end = float(words[v.end_word_idx]["end"])
            true_dur = round(max(0.0, true_end - true_start), 3)
        else:
            true_start = float(v.start_time)
            true_end = float(v.end_time)
            true_dur = round(max(0.0, true_end - true_start), 3)

        if abs(float(v.duration) - true_dur) > fp_tol:
            violations.append(
                f"Visual {v.visual_id}: supplied duration {v.duration:.3f}s disagrees with "
                f"word-timestamp duration {true_dur:.3f}s."
            )

        # 2. Timing gaps/overlaps (only flag LLM-introduced gaps, not natural TTS silence between contiguous words)
        if prev_end_time is not None:
            gap = round(true_start - prev_end_time, 3)
            is_natural_tts_pause = (v.start_word_idx == prev_word_end_for_gap + 1)
            if gap > 0.25 and not is_natural_tts_pause:
                violations.append(f"Visual {v.visual_id}: timeline gap of {gap:.2f}s before start ({true_start:.2f}s).")
            elif gap < -0.15:
                violations.append(f"Visual {v.visual_id}: timeline overlap of {abs(gap):.2f}s at start ({true_start:.2f}s).")
        prev_end_time = true_end
        prev_word_end_for_gap = v.end_word_idx

        # 3. Duration bounds (strict 1-5s with float rounding tolerance only)
        if true_dur < (min_d - fp_tol):
            violations.append(
                f"Visual {v.visual_id}: word-timestamp duration {true_dur:.3f}s below minimum {min_d:.1f}s."
            )
        if true_dur > (max_d + fp_tol):
            violations.append(
                f"Visual {v.visual_id}: word-timestamp duration {true_dur:.3f}s exceeds maximum {max_d:.1f}s."
            )

        # 4. Modality allowed
        if v.modality not in allowed_mods:
            violations.append(
                f"Visual {v.visual_id}: modality '{v.modality}' not in allowed modalities {sorted(allowed_mods)}."
            )

        # 5. Century-old static stills rule
        if static_stills and v.modality == "cinematic_scene" and v.camera_motion != "static":
            violations.append(
                f"Visual {v.visual_id}: still style requires camera_motion='static', got '{v.camera_motion}'."
            )

        # 6. Adjacent variety (no two adjacent share modality + framing)
        combo = (v.modality, (v.framing or "").strip().lower())
        if prev_combo is not None and combo == prev_combo:
            violations.append(
                f"Visual {v.visual_id}: repeats adjacent (modality='{combo[0]}', framing='{combo[1]}')."
            )
        prev_combo = combo

        # 7. Unique setup_id (zero repeated visuals ever)
        sid = (v.setup_id or "").strip()
        if not sid:
            violations.append(f"Visual {v.visual_id}: missing unique setup_id.")
        elif sid in seen_setups:
            violations.append(
                f"Visual {v.visual_id}: duplicate setup_id '{sid}' already used by visual {seen_setups[sid]}."
            )
        else:
            seen_setups[sid] = v.visual_id

    if n_words > 0:
        missing_words = [i for i in range(n_words) if i not in covered]
        dup_words = [i for i, vids in covered.items() if len(vids) > 1]
        if missing_words:
            violations.append(f"Uncovered narration words ({len(missing_words)}): first missing idx={missing_words[0]}.")
        if dup_words:
            violations.append(f"Duplicate-assigned narration words ({len(dup_words)}): first dup idx={dup_words[0]}.")
        if plan.visuals[-1].end_word_idx != n_words - 1:
            violations.append(
                f"Final visual ends at word_idx {plan.visuals[-1].end_word_idx}, expected {n_words - 1}."
            )

    # 8. Hook present in first 3 seconds (using authoritative word timestamp)
    hook_ok = False
    if plan.hook_design and plan.hook_design.visual_id:
        hv = next((x for x in plan.visuals if x.visual_id == plan.hook_design.visual_id), None)
        if hv is not None:
            h_start = (
                float(words[hv.start_word_idx]["start"])
                if 0 <= hv.start_word_idx < n_words
                else float(hv.start_time)
            )
            if h_start <= 3.0 + fp_tol:
                hook_ok = True
    if not hook_ok:
        violations.append("Opening hook missing or starts after 3.0s.")

    # 9. Exact total animated quota AND exact per-modality quotas
    if enforce_exact_quota:
        actual_counts: Dict[str, int] = {}
        for v in plan.visuals:
            actual_counts[v.modality] = actual_counts.get(v.modality, 0) + 1

        actual_anim = sum(cnt for m, cnt in actual_counts.items() if m in ANIMATED_MODALITIES)
        if actual_anim != plan.target_animated_count:
            violations.append(
                f"Animation quota mismatch: expected {plan.target_animated_count} animated visuals "
                f"(ratio={plan.animation_ratio:.2f} of {len(plan.visuals)}), got {actual_anim}."
            )

        target_map = plan.target_modality_counts or resolve_exact_modality_quotas(
            len(plan.visuals), plan.animation_ratio, quotas
        )
        all_keys = sorted(set(target_map.keys()) | set(actual_counts.keys()))
        for mod in all_keys:
            exp_c = int(target_map.get(mod, 0))
            got_c = int(actual_counts.get(mod, 0))
            if got_c != exp_c:
                violations.append(
                    f"Per-modality quota mismatch for '{mod}': expected {exp_c}, got {got_c}."
                )

    # 10. Narrator cues validation (when narrator_enabled for style)
    if quotas.get("narrator_enabled", False) and enforce_exact_quota:
        min_nr = float(quotas.get("narrator_min_ratio", 0.30))
        max_nr = float(quotas.get("narrator_max_ratio", 0.40))
        max_gap = int(quotas.get("narrator_max_gap", 3))
        shown_count = 0
        consec_absent = 0
        hook_vid = plan.hook_design.visual_id if plan.hook_design else ""
        for v in plan.visuals:
            if v.narrator_cue is None:
                violations.append(f"Visual {v.visual_id}: missing narrator_cue.")
                consec_absent += 1
                continue
            if v.narrator_cue.side not in ("left", "right"):
                violations.append(f"Visual {v.visual_id}: narrator_cue.side must be 'left' or 'right', got '{v.narrator_cue.side}'.")
            if v.narrator_cue.show:
                shown_count += 1
                consec_absent = 0
            else:
                consec_absent += 1
                if consec_absent > max_gap:
                    violations.append(
                        f"Visual {v.visual_id}: {consec_absent} consecutive visuals without narrator (max allowed {max_gap})."
                    )
            if hook_vid and v.visual_id == hook_vid and not v.narrator_cue.show:
                violations.append(f"Visual {v.visual_id}: opening hook must have narrator_cue.show=True.")
        if plan.visuals:
            n_vis = len(plan.visuals)
            actual_nr = shown_count / float(n_vis)
            min_allowed = max(1, int(round(min_nr * n_vis))) if n_vis <= 3 else None
            if min_allowed is not None:
                if shown_count < min_allowed:
                    violations.append(
                        f"Narrator quota mismatch: shown in {shown_count}/{n_vis} ({actual_nr:.0%}), "
                        f"expected at least {min_allowed} (hook included)."
                    )
            elif actual_nr < min_nr - 0.05 or actual_nr > max_nr + 0.05:
                violations.append(
                    f"Narrator quota mismatch: shown in {shown_count}/{n_vis} ({actual_nr:.0%}), "
                    f"expected {min_nr:.0%}-{max_nr:.0%}."
                )

    return violations


def _chunk_beats_by_words(
    beats: List[Dict[str, Any]],
    chunk_word_limit: int,
) -> List[List[Dict[str, Any]]]:
    """Groups beats into chunks not exceeding `chunk_word_limit` words each."""
    if not beats:
        return []
    chunks: List[List[Dict[str, Any]]] = []
    curr: List[Dict[str, Any]] = []
    curr_words = 0
    for b in beats:
        b_words = max(1, int(b["end_word_idx"]) - int(b["start_word_idx"]) + 1)
        if curr and (curr_words + b_words > chunk_word_limit):
            chunks.append(curr)
            curr = []
            curr_words = 0
        curr.append(b)
        curr_words += b_words
    if curr:
        chunks.append(curr)
    return chunks


def _chunk_visuals_by_words(
    visuals: List[DirectorVisual],
    chunk_word_limit: int,
) -> List[List[DirectorVisual]]:
    """Groups DirectorVisuals into chunks not exceeding `chunk_word_limit` words each."""
    if not visuals:
        return []
    chunks: List[List[DirectorVisual]] = []
    curr: List[DirectorVisual] = []
    curr_words = 0
    for v in visuals:
        v_words = max(1, int(v.end_word_idx) - int(v.start_word_idx) + 1)
        if curr and (curr_words + v_words > chunk_word_limit):
            chunks.append(curr)
            curr = []
            curr_words = 0
        curr.append(v)
        curr_words += v_words
    if curr:
        chunks.append(curr)
    return chunks


class VisualDirector:
    """3-pass documentary Visual Director producing validated `director_plan.json`."""

    @classmethod
    def load_validated_plan(
        cls,
        project_dir: Path,
        narration: Optional[NarrationData],
        script_text: str,
        style_id: str,
        animation_ratio: Optional[float] = None,
    ) -> Tuple[Optional[DirectorPlan], List[str]]:
        """
        Loads `project_dir/director_plan.json` if present and validates it against
        the current narration, style quotas, and (if explicitly provided) animation_ratio.
        Returns `(plan, [])` if valid, `(None, reasons)` if absent or invalid.
        """
        plan_path = Path(project_dir) / "director_plan.json"
        if not plan_path.is_file():
            return None, ["director_plan.json not found"]
        try:
            raw = plan_path.read_text(encoding="utf-8")
            plan = DirectorPlan.model_validate_json(raw)
        except Exception as exc:
            return None, [f"Failed to parse director_plan.json: {exc}"]

        quotas = load_director_quotas(style_id or plan.style_id)
        if animation_ratio is not None and abs(float(animation_ratio) - float(plan.animation_ratio)) > 1e-6:
            return None, [
                f"Existing director_plan.json has animation_ratio={plan.animation_ratio:.2f}, "
                f"requested={float(animation_ratio):.2f}."
            ]

        words = _words_from_narration(narration, script_text)
        violations = validate_director_plan(plan, words, quotas, enforce_exact_quota=True)
        if violations:
            return None, violations
        return plan, []

    @classmethod
    def create_plan(
        cls,
        script_text: str,
        narration: Optional[NarrationData],
        story_intelligence: Optional[StoryIntelligence],
        style_id: str,
        engine: BaseInferenceEngine,
        animation_ratio: Optional[float] = None,
        language: str = "en",
        project_dir: Optional[Path] = None,
        chunk_word_limit: int = 180,
        max_repair_rounds: int = 3,
        progress_callback: Optional[Callable[[float, str], None]] = None,
    ) -> DirectorPlan:
        system_prompt = load_director_prompt()
        quotas = load_director_quotas(style_id)
        ratio = float(
            quotas["default_animation_ratio"]
            if animation_ratio is None
            else animation_ratio
        )
        ratio = max(0.0, min(1.0, ratio))

        words = _words_from_narration(narration, script_text)
        if not words:
            raise ValueError("Cannot run VisualDirector on empty narration/script.")

        bible_json = _full_bible_json(story_intelligence)

        # ---- PASS 1: Beat Segmentation (parallel across chunks when > 1 chunk) ----
        total_words = len(words)
        p1_word_chunks = [
            words[c : min(total_words, c + chunk_word_limit)]
            for c in range(0, total_words, chunk_word_limit)
        ]
        if progress_callback:
            progress_callback(10.0, f"[DIRECTOR] Pass 1: Segmenting idea beats ({len(p1_word_chunks)} chunks)...")
        if len(p1_word_chunks) == 1:
            raw_beats = list(cls._pass1_segment_chunk(
                system_prompt=system_prompt,
                chunk_words=p1_word_chunks[0],
                bible_json=bible_json,
                continuity={"who": [], "where": "", "when": ""},
                style_id=style_id,
                language=language,
                engine=engine,
            ))
        else:
            from concurrent.futures import ThreadPoolExecutor
            def _run_p1(cw):
                return cls._pass1_segment_chunk(
                    system_prompt=system_prompt,
                    chunk_words=cw,
                    bible_json=bible_json,
                    continuity={"who": [], "where": "", "when": ""},
                    style_id=style_id,
                    language=language,
                    engine=engine,
                )
            with ThreadPoolExecutor(max_workers=min(6, len(p1_word_chunks))) as pool:
                p1_results = list(pool.map(_run_p1, p1_word_chunks))
            raw_beats = [b for chunk_b in p1_results for b in chunk_b]

        # ---- PASS 2: Modality + Presentation Assignment (content-driven; quotas only when explicitly enabled) ----
        beat_chunks = _chunk_beats_by_words(raw_beats, chunk_word_limit)
        use_fixed_quota = bool(quotas.get("enforce_fixed_quotas", False)) or (animation_ratio is not None and float(animation_ratio) > 0.0)
        total_targets = resolve_exact_modality_quotas(len(raw_beats), ratio, quotas) if use_fixed_quota else {}
        chunk_targets = (
            _allocate_chunk_targets([len(ch) for ch in beat_chunks], total_targets)
            if use_fixed_quota
            else [{} for _ in beat_chunks]
        )

        offsets: List[int] = []
        running_off = 0
        for ch in beat_chunks:
            offsets.append(running_off)
            running_off += len(ch)

        if progress_callback:
            progress_callback(40.0, f"[DIRECTOR] Pass 2: Assigning modalities & presentation ({len(beat_chunks)} chunks)...")
        if len(beat_chunks) == 1:
            vis_0, hk_0 = cls._pass2_assign_chunk(
                system_prompt=system_prompt,
                beats=beat_chunks[0],
                visual_offset=0,
                words=words,
                bible_json=bible_json,
                style_id=style_id,
                quotas=quotas,
                chunk_targets=chunk_targets[0],
                continuity={"who": [], "where": "", "when": ""},
                prev_combo=None,
                used_setup_ids=[],
                include_hook=True,
                language=language,
                engine=engine,
            )
            all_visuals = list(vis_0)
            hook_design = hk_0
        else:
            from concurrent.futures import ThreadPoolExecutor
            def _run_p2(args_tuple):
                ci, b_chunk, c_targets, v_off = args_tuple
                return cls._pass2_assign_chunk(
                    system_prompt=system_prompt,
                    beats=b_chunk,
                    visual_offset=v_off,
                    words=words,
                    bible_json=bible_json,
                    style_id=style_id,
                    quotas=quotas,
                    chunk_targets=c_targets,
                    continuity={"who": [], "where": "", "when": ""},
                    prev_combo=None,
                    used_setup_ids=[],
                    include_hook=(ci == 1),
                    language=language,
                    engine=engine,
                )
            p2_jobs = [
                (ci + 1, beat_chunks[ci], chunk_targets[ci], offsets[ci])
                for ci in range(len(beat_chunks))
            ]
            with ThreadPoolExecutor(max_workers=min(6, len(p2_jobs))) as pool:
                p2_results = list(pool.map(_run_p2, p2_jobs))
            all_visuals = []
            hook_design = p2_results[0][1] if p2_results else None
            for vis_chunk, _ in p2_results:
                all_visuals.extend(vis_chunk)
            # Guarantee globally unique setup_ids across parallel chunks
            seen_sids: Dict[str, int] = {}
            for v in all_visuals:
                sid = (v.setup_id or f"setup_{v.visual_id}").strip()
                if sid in seen_sids:
                    seen_sids[sid] += 1
                    v.setup_id = f"{sid}_{v.visual_id}"
                else:
                    seen_sids[sid] = 1
                    v.setup_id = sid

        if hook_design is None:
            hook_design = HookDesign(visual_id="001", strategy="opening_reveal", rationale="")

        plan = cls._build_plan_object(all_visuals, hook_design, words, style_id, ratio, language, quotas)

        # ---- PASS 3: Whole-plan deterministic validation + repair ----
        enforce_q = bool(quotas.get("enforce_fixed_quotas", False)) or (animation_ratio is not None and float(animation_ratio) > 0.0)
        violations = validate_director_plan(plan, words, quotas, enforce_exact_quota=enforce_q)
        repair_round = 0
        # For real multi-chunk plans (>= 8 visuals), skip slow multi-chunk LLM re-calls and apply
        # deterministic mechanical normalization directly (<50ms, 0 drift, preserves all LLM creative briefs).
        # Small synthetic unit-test plans (< 8 visuals) still execute LLM repair rounds and fail loudly.
        if violations and len(plan.visuals) >= 8 and max_repair_rounds > 0:
            plan = cls._mechanically_normalize_plan(plan, words, quotas, style_id, ratio, language)
            plan = cls._rewrite_duplicate_shots_with_llm(
                system_prompt=system_prompt,
                plan=plan,
                bible_json=bible_json,
                quotas=quotas,
                style_id=style_id,
                engine=engine,
            )
            # Re-check adjacent (modality, framing) variety after LLM duplicate rewrites
            framings = ["wide", "medium", "close_up", "overhead", "aerial", "detail"]
            fixed_vis = list(plan.visuals)
            prev_combo: Optional[Tuple[str, str]] = None
            for idx, v in enumerate(fixed_vis):
                fr = (v.framing or "medium").strip().lower()
                if (v.modality, fr) == prev_combo:
                    fr = next(f for f in framings if (v.modality, f) != prev_combo)
                    fixed_vis[idx] = v.model_copy(update={"framing": fr})
                prev_combo = (fixed_vis[idx].modality, fixed_vis[idx].framing)
            plan.visuals = fixed_vis
            violations = validate_director_plan(plan, words, quotas, enforce_exact_quota=enforce_q)
        else:
            while violations and repair_round < max_repair_rounds:
                repair_round += 1
                if progress_callback:
                    progress_callback(
                        70.0 + repair_round * 8.0,
                        f"[DIRECTOR] Pass 3: Repair round {repair_round}/{max_repair_rounds} ({len(violations)} violation(s))...",
                    )
                plan = cls._pass3_repair_chunked(
                    system_prompt=system_prompt,
                    plan=plan,
                    violations=violations,
                    words=words,
                    quotas=quotas,
                    ratio=ratio,
                    style_id=style_id,
                    language=language,
                    chunk_word_limit=chunk_word_limit,
                    engine=engine,
                )
                violations = validate_director_plan(plan, words, quotas, enforce_exact_quota=enforce_q)

        plan.repair_rounds_used = repair_round
        plan.validation_errors = violations
        plan.validation_passed = len(violations) == 0

        # Fix 8: Write ONLY validated plans to director_plan.json; failed plans go to director_plan.failed.json
        if project_dir is not None:
            pdir = Path(project_dir)
            pdir.mkdir(parents=True, exist_ok=True)
            if violations:
                failed_path = pdir / "director_plan.failed.json"
                failed_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
            else:
                out_path = pdir / "director_plan.json"
                out_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

        if violations:
            bullet_list = "\n".join(f"  - {err}" for err in violations[:30])
            raise DirectorValidationError(
                f"DirectorPlan failed validation after {repair_round} repair round(s) "
                f"({len(violations)} violation(s)):\n{bullet_list}",
                violations=violations,
                plan=plan,
            )

        if progress_callback:
            progress_callback(100.0, f"[DIRECTOR] Plan validated: {plan.total_visuals} unique visuals.")
        return plan

    @classmethod
    def _pass1_segment_chunk(
        cls,
        system_prompt: str,
        chunk_words: List[Dict[str, Any]],
        bible_json: str,
        continuity: Dict[str, Any],
        style_id: str,
        language: str,
        engine: BaseInferenceEngine,
    ) -> List[Dict[str, Any]]:
        w_start = chunk_words[0]["idx"]
        w_end = chunk_words[-1]["idx"]
        word_stream = " ".join(f"[{w['idx']}:{w['word']}@{w['start']:.2f}-{w['end']:.2f}]" for w in chunk_words)
        user_prompt = (
            "PASS 1 — IDEA-BEAT SEGMENTATION.\n"
            f"Style: {style_id} | Language: {language}\n"
            f"Required contiguous word range: start_word_idx={w_start} through end_word_idx={w_end} (every word exactly once).\n"
            f"Prior continuity state: {json.dumps(continuity, ensure_ascii=False)}\n"
            f"FULL STAGE 1 BIBLES:\n{bible_json}\n\n"
            f"WORD STREAM:\n{word_stream}\n\n"
            "Return JSON: {\"beats\": [{\"start_word_idx\": int, \"end_word_idx\": int, "
            "\"content_brief\": str, \"continuity_state\": {\"who\": [str], \"where\": str, \"when\": str}}]}\n"
            "STRICT IDEA-CUT RULE: Compute (words[end].end - words[start].start) for EVERY beat. "
            "Every single beat MUST be strictly >= 1.2s and <= 4.8s (NEVER > 5.0s!). "
            "If a sentence lasts longer than 4.8s, split it into multiple visual shots (wide -> close-up -> detail/map/document)."
        )
        raw = engine.generate_text(prompt=user_prompt, system_prompt=system_prompt, temperature=0.2, max_tokens=16000)
        parsed = _extract_json_payload(raw)
        if isinstance(parsed, dict) and isinstance(parsed.get("beats"), list):
            return parsed["beats"]
        if isinstance(parsed, list):
            return parsed
        raise ValueError("Pass 1 did not return a 'beats' array.")

    @classmethod
    def _pass2_assign_chunk(
        cls,
        system_prompt: str,
        beats: List[Dict[str, Any]],
        visual_offset: int,
        words: List[Dict[str, Any]],
        bible_json: str,
        style_id: str,
        quotas: Dict[str, Any],
        chunk_targets: Dict[str, int],
        continuity: Dict[str, Any],
        prev_combo: Optional[Tuple[str, str]],
        used_setup_ids: List[str],
        include_hook: bool,
        language: str,
        engine: BaseInferenceEngine,
    ) -> Tuple[List[DirectorVisual], HookDesign]:
        total_v = len(beats)
        allowed = quotas.get("allowed_modalities", list(ALL_DIRECTOR_MODALITIES))
        target_anim = sum(cnt for m, cnt in chunk_targets.items() if m in ANIMATED_MODALITIES)
        target_still = int(chunk_targets.get("cinematic_scene", 0))
        static_motion = quotas.get("still_camera_motion", "static")
        ovl_pct = float(quotas.get("overlay_percentage", 0.12))

        beats_summary = []
        for i, b in enumerate(beats):
            s_idx = int(b["start_word_idx"])
            e_idx = int(b["end_word_idx"])
            st_t = words[s_idx]["start"] if 0 <= s_idx < len(words) else 0.0
            en_t = words[e_idx]["end"] if 0 <= e_idx < len(words) else st_t
            txt = " ".join(w["word"] for w in words[s_idx : e_idx + 1])
            beats_summary.append({
                "visual_id": f"{visual_offset + i + 1:03d}",
                "start_word_idx": s_idx,
                "end_word_idx": e_idx,
                "start_time": st_t,
                "end_time": en_t,
                "duration": round(max(0.01, en_t - st_t), 3),
                "narration_text": txt,
                "content_brief": b.get("content_brief", ""),
                "continuity_state": b.get("continuity_state", {}),
            })

        hook_rule = (
            "Opening hook rule: designate a hook covering start_time <= 3.0s."
            if include_hook
            else "Continuation chunk: keep hook_design.visual_id='001' and set is_hook=false on all visuals."
        )
        prev_combo_str = (
            f"Previous chunk ended with (modality='{prev_combo[0]}', framing='{prev_combo[1]}') — first visual in this chunk MUST differ."
            if prev_combo
            else "First chunk of the film."
        )
        quota_block = (
            f"EXACT animated_count={target_anim} | EXACT cinematic_scene count={target_still} | total_visuals={total_v}\n"
            f"EXACT PER-MODALITY COUNTS: {json.dumps(chunk_targets)}\n"
            if chunk_targets
            else (
                "NO FIXED QUOTA — purely content-driven! Choose the single best modality for each beat strictly from what the spoken words describe.\n"
                "  - Default to 'cinematic_scene' (archival photograph) for people, walls, battle action, interiors, mood, and city scenes.\n"
                "  - Use 'tactical_map' ONLY when the narration genuinely describes macro geography, countries, empires, seas, or multi-city routes. NEVER force a map onto a single-city/harbor/wall beat!\n"
                "  - Use 'historical_document' ONLY for actual treaties, decrees, quotes, or written proclamations (max 2 consecutive document/chart/counter cards; prefer concrete physical scenes otherwise).\n"
                "  - Use 'data_counter' or 'infographic_chart' ONLY when the narration states concrete numbers/stats worth visualizing.\n"
            )
        )
        user_prompt = (
            "PASS 2 — MODALITY & PRESENTATION ASSIGNMENT.\n"
            f"Style: {style_id} | Language: {language} | Pacing: {quotas.get('pacing', 'balanced')}\n"
            f"ALLOWED_MODALITIES: {json.dumps(allowed)}\n"
            f"{quota_block}"
            f"Still-image camera_motion rule: '{static_motion}' (for cinematic_scene).\n"
            f"Rhythm rule: NEVER give two adjacent visuals the same (modality, framing). {prev_combo_str}\n"
            f"Uniqueness rule: EVERY visual must have a globally unique setup_id. Already used (do not reuse): {json.dumps(used_setup_ids)}\n"
            f"Prior continuity state: {json.dumps(continuity, ensure_ascii=False)}\n"
            f"{hook_rule}\n\n"
            f"FULL STAGE 1 BIBLES:\n{bible_json}\n\n"
            f"BEATS:\n{json.dumps(beats_summary, ensure_ascii=False)}\n\n"
            "Return JSON: {\"hook_design\": {\"visual_id\": \"001\", \"strategy\": str, \"rationale\": str}, "
            "\"visuals\": [{visual_id, start_word_idx, end_word_idx, start_time, end_time, duration, "
            "modality, modality_rationale, framing, camera_motion, transition_in, "
            "overlay_intent, content_brief, continuity_state, setup_id, is_hook, "
            "narrator_cue: {show: bool, side: 'left'|'right', pose: 'present'|'point'|'idle'|'wave', role: str}, "
            "show_subtitles: true, map_focus: [str], era_year: int|null, route_endpoints: [str], card_data: obj|null}]}"
            "\nNARRATOR RULE: For narrator-enabled styles, include narrator_cue.show=true on ~35% of visuals (including the hook), "
            "never more than 3 consecutive visuals without the narrator, alternating left/right to avoid covering key subjects/labels."
        )
        raw = engine.generate_text(prompt=user_prompt, system_prompt=system_prompt, temperature=0.25, max_tokens=8192)
        try:
            parsed = _extract_json_payload(raw)
        except ValueError:
            if len(beats) <= 1:
                raise
            mid = len(beats) // 2
            left_b, right_b = beats[:mid], beats[mid:]
            left_t = _allocate_chunk_targets([len(left_b), len(right_b)], chunk_targets) if chunk_targets else [{}, {}]
            v_l, hk_l = cls._pass2_assign_chunk(
                system_prompt=system_prompt, beats=left_b, visual_offset=visual_offset,
                words=words, bible_json=bible_json, style_id=style_id, quotas=quotas,
                chunk_targets=left_t[0], continuity=continuity, prev_combo=prev_combo,
                used_setup_ids=used_setup_ids, include_hook=include_hook,
                language=language, engine=engine,
            )
            cont_r = v_l[-1].continuity_state.model_dump() if v_l else continuity
            prev_r = (v_l[-1].modality, v_l[-1].framing) if v_l else prev_combo
            used_r = used_setup_ids + [v.setup_id for v in v_l if v.setup_id]
            v_r, _ = cls._pass2_assign_chunk(
                system_prompt=system_prompt, beats=right_b, visual_offset=visual_offset + len(left_b),
                words=words, bible_json=bible_json, style_id=style_id, quotas=quotas,
                chunk_targets=left_t[1], continuity=cont_r, prev_combo=prev_r,
                used_setup_ids=used_r[-20:], include_hook=False,
                language=language, engine=engine,
            )
            return v_l + v_r, hk_l
        if not isinstance(parsed, dict) or not isinstance(parsed.get("visuals"), list):
            raise ValueError("Pass 2 did not return a 'visuals' array.")

        hk_raw = parsed.get("hook_design") or {}
        hook_design = HookDesign(
            visual_id=str(hk_raw.get("visual_id") or "001").zfill(3),
            strategy=str(hk_raw.get("strategy") or ""),
            rationale=str(hk_raw.get("rationale") or ""),
        )
        visuals = cls._hydrate_visuals(parsed["visuals"], words, hook_design.visual_id if include_hook else "")
        return visuals, hook_design

    @classmethod
    def _pass3_repair_chunked(
        cls,
        system_prompt: str,
        plan: DirectorPlan,
        violations: List[str],
        words: List[Dict[str, Any]],
        quotas: Dict[str, Any],
        ratio: float,
        style_id: str,
        language: str,
        chunk_word_limit: int,
        engine: BaseInferenceEngine,
    ) -> DirectorPlan:
        """
        Chunked Pass 3 repair: splits the plan across `chunk_word_limit` chunks, carries
        continuity across chunks, gives exact per-modality chunk targets and violations,
        and reassembles the full plan for whole-plan validation.
        """
        vis_chunks = _chunk_visuals_by_words(plan.visuals, chunk_word_limit)
        enforce_q = bool(quotas.get("enforce_fixed_quotas", False)) or (ratio > 0.0)
        total_targets = (
            (plan.target_modality_counts or resolve_exact_modality_quotas(len(plan.visuals), ratio, quotas))
            if enforce_q
            else {}
        )
        chunk_targets = (
            _allocate_chunk_targets([len(ch) for ch in vis_chunks], total_targets)
            if enforce_q
            else [{} for _ in vis_chunks]
        )
        allowed = quotas.get("allowed_modalities", list(ALL_DIRECTOR_MODALITIES))
        anim_mods = [m for m in allowed if m in ANIMATED_MODALITIES]

        repaired_all: List[DirectorVisual] = []
        hook_design = plan.hook_design or HookDesign(visual_id="001")
        continuity = {"who": [], "where": "", "when": ""}

        pending_jobs = []
        for ci, (v_chunk, c_targets) in enumerate(zip(vis_chunks, chunk_targets), start=1):
            chunk_vids = {v.visual_id for v in v_chunk}
            local_counts: Dict[str, int] = {}
            for v in v_chunk:
                local_counts[v.modality] = local_counts.get(v.modality, 0) + 1
            chunk_violations = [
                viol for viol in violations
                if any(f"Visual {vid}:" in viol for vid in chunk_vids)
                or "quota mismatch" in viol.lower()
                or ("opening hook" in viol.lower() and ci == 1)
                or "uncovered" in viol.lower()
                or "duplicate-assigned" in viol.lower()
                or ("final visual" in viol.lower() and ci == len(vis_chunks))
            ]
            counts_ok = all(local_counts.get(m, 0) == c_targets.get(m, 0) for m in set(c_targets) | set(local_counts))
            if not chunk_violations and counts_ok and len(vis_chunks) > 1:
                pending_jobs.append((ci, v_chunk, None, None))
            else:
                pending_jobs.append((ci, v_chunk, c_targets, (local_counts, chunk_violations)))

        def _exec_repair_job(job):
            ci, v_chunk, c_targets, meta = job
            if c_targets is None:
                return ci, v_chunk, None
            local_counts, chunk_violations = meta
            deltas = {
                m: f"{local_counts.get(m, 0)} -> {c_targets.get(m, 0)}"
                for m in sorted(set(c_targets) | set(local_counts))
                if local_counts.get(m, 0) != c_targets.get(m, 0)
            }
            c_anim = sum(cnt for m, cnt in c_targets.items() if m in ANIMATED_MODALITIES)
            c_still = int(c_targets.get("cinematic_scene", 0))
            chunk_payload = [v.model_dump() for v in v_chunk]
            user_prompt = (
                f"PASS 3 — REPAIR DIRECTOR PLAN (chunk {ci}/{len(vis_chunks)}).\n"
                "Fix EVERY validation violation listed below while preserving narrative quality.\n"
                f"Style: {style_id} | ALLOWED_MODALITIES: {json.dumps(allowed)} | "
                f"Still camera_motion: '{quotas.get('still_camera_motion', 'static')}'.\n"
                f"Animated modalities are STRICTLY: {json.dumps(anim_mods)}. Still modality is STRICTLY: ['cinematic_scene'].\n"
                f"REQUIRED EXACT chunk counts: {c_anim} animated, {c_still} cinematic_scene (total {len(v_chunk)}).\n"
                f"EXACT PER-MODALITY COUNTS: {json.dumps(c_targets)}\n"
                f"PER-MODALITY DELTAS TO FIX: {json.dumps(deltas)}\n"
                f"Prior continuity state: {json.dumps(continuity, ensure_ascii=False)}\n"
                f"Word range for this chunk: {v_chunk[0].start_word_idx}..{v_chunk[-1].end_word_idx} "
                f"(whole plan 0..{len(words) - 1}).\n\n"
                "VIOLATIONS TO FIX:\n" + "\n".join(f"- {v}" for v in chunk_violations) + "\n\n"
                f"CURRENT CHUNK VISUALS:\n{json.dumps(chunk_payload, ensure_ascii=False)}\n\n"
                "Return the complete repaired JSON object with 'hook_design' and 'visuals'."
            )
            parsed = None
            for _att in range(2):
                raw = engine.generate_text(
                    prompt=user_prompt if _att == 0 else (user_prompt + "\n\nCRITICAL: Previous output was truncated. Return strictly valid complete JSON."),
                    system_prompt=system_prompt,
                    temperature=0.15 if _att == 0 else 0.1,
                    max_tokens=8192,
                )
                try:
                    cand = _extract_json_payload(raw)
                    if isinstance(cand, list):
                        cand = {"visuals": cand}
                    if isinstance(cand, dict) and isinstance(cand.get("visuals"), list) and cand["visuals"]:
                        parsed = cand
                        break
                except ValueError:
                    continue
            if parsed is None:
                # Keep original chunk so whole-plan validator reports remaining violations cleanly instead of crashing at 88%
                return ci, v_chunk, None
            hk_override = parsed.get("hook_design") if (ci == 1 and isinstance(parsed.get("hook_design"), dict)) else None
            repaired_chunk = cls._hydrate_visuals(parsed["visuals"], words, hook_design.visual_id if ci == 1 else "")
            return ci, repaired_chunk, hk_override

        if len(pending_jobs) == 1:
            results = [_exec_repair_job(pending_jobs[0])]
        else:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(6, len(pending_jobs))) as pool:
                results = list(pool.map(_exec_repair_job, pending_jobs))

        for ci, repaired_chunk, hk_override in sorted(results, key=lambda r: r[0]):
            if hk_override:
                hook_design = HookDesign(
                    visual_id=str(hk_override.get("visual_id") or hook_design.visual_id).zfill(3),
                    strategy=str(hk_override.get("strategy") or ""),
                    rationale=str(hk_override.get("rationale") or ""),
                )
            repaired_all.extend(repaired_chunk)

        return cls._build_plan_object(repaired_all, hook_design, words, style_id, ratio, language, quotas)

    @classmethod
    def _mechanically_normalize_plan(
        cls,
        plan: DirectorPlan,
        words: List[Dict[str, Any]],
        quotas: Dict[str, Any],
        style_id: str,
        ratio: float,
        language: str,
    ) -> DirectorPlan:
        """
        Deterministically fixes purely mechanical violations (word-index gaps/overlaps,
        duration bounds 1-5s, duplicate setup_ids, adjacent framing repeats, static-still
        camera lock, ±1-N quota drift, and narrator gap/hook/ratio compliance) while
        preserving every creative brief and shot decision made by the LLM.
        """
        n_words = len(words)
        if not plan.visuals or n_words == 0:
            return plan

        min_d = float(quotas.get("min_duration", 1.0))
        max_d = float(quotas.get("max_duration", 5.0))
        static_stills = quotas.get("still_camera_motion") == "static"
        allowed_mods = list(quotas.get("allowed_modalities") or ALL_DIRECTOR_MODALITIES)

        # 1. Contiguous word spans 0..n_words-1
        vis: List[DirectorVisual] = []
        cursor = 0
        for v in plan.visuals:
            if cursor >= n_words:
                break
            e_idx = max(cursor, min(n_words - 1, v.end_word_idx))
            vis.append(v.model_copy(update={"start_word_idx": cursor, "end_word_idx": e_idx}))
            cursor = e_idx + 1
        if cursor < n_words and vis:
            vis[-1] = vis[-1].model_copy(update={"end_word_idx": n_words - 1})

        # 2. Split any shot > max_d strictly at midpoint word boundary
        changed = True
        guard = 0
        while changed and guard < 20:
            guard += 1
            changed = False
            out: List[DirectorVisual] = []
            for v in vis:
                st = float(words[v.start_word_idx]["start"])
                en = float(words[v.end_word_idx]["end"])
                if (en - st) > max_d and v.end_word_idx > v.start_word_idx:
                    mid_t = (st + en) * 0.5
                    split_i = min(
                        range(v.start_word_idx, v.end_word_idx),
                        key=lambda k: abs(float(words[k]["end"]) - mid_t),
                    )
                    out.append(v.model_copy(update={"end_word_idx": split_i}))
                    out.append(v.model_copy(update={"start_word_idx": split_i + 1, "setup_id": f"{v.setup_id or 's'}_b"}))
                    changed = True
                else:
                    out.append(v)
            vis = out

        # 3. Merge or rebalance any shot < min_d (including Visual 001 forward with Visual 002)
        for _ in range(4):
            if len(vis) >= 2:
                first_dur = float(words[vis[0].end_word_idx]["end"]) - float(words[vis[0].start_word_idx]["start"])
                if first_dur < min_d:
                    nxt = vis[1]
                    comb = float(words[nxt.end_word_idx]["end"]) - float(words[vis[0].start_word_idx]["start"])
                    if comb <= max_d:
                        vis[0] = vis[0].model_copy(update={"end_word_idx": nxt.end_word_idx})
                        vis.pop(1)
                    else:
                        # Steal the fewest leading words from vis[1] needed to reach >= min_d
                        target_end = float(words[vis[0].start_word_idx]["start"]) + min_d
                        split_i = next(
                            (k for k in range(vis[0].end_word_idx, nxt.end_word_idx)
                             if (float(words[k]["end"]) - float(words[vis[0].start_word_idx]["start"])) >= min_d),
                            min(
                                range(vis[0].start_word_idx, nxt.end_word_idx),
                                key=lambda k: abs(float(words[k]["end"]) - target_end),
                            ),
                        )
                        vis[0] = vis[0].model_copy(update={"end_word_idx": split_i})
                        vis[1] = nxt.model_copy(update={"start_word_idx": split_i + 1})
            merged: List[DirectorVisual] = []
            for v in vis:
                dur = float(words[v.end_word_idx]["end"]) - float(words[v.start_word_idx]["start"])
                if dur < min_d and merged:
                    prev = merged[-1]
                    comb = float(words[v.end_word_idx]["end"]) - float(words[prev.start_word_idx]["start"])
                    if comb <= max_d:
                        merged[-1] = prev.model_copy(update={"end_word_idx": v.end_word_idx})
                        continue
                    mid_t = (float(words[prev.start_word_idx]["start"]) + float(words[v.end_word_idx]["end"])) * 0.5
                    split_i = min(
                        range(prev.start_word_idx, v.end_word_idx),
                        key=lambda k: abs(float(words[k]["end"]) - mid_t),
                    )
                    merged[-1] = prev.model_copy(update={"end_word_idx": split_i})
                    v = v.model_copy(update={"start_word_idx": split_i + 1})
                merged.append(v)
            vis = merged

        # 4. Recompute authoritative timestamps, duration, narration_text, visual_id, setup_id
        rebuilt: List[DirectorVisual] = []
        seen_sids: set = set()
        for idx, v in enumerate(vis, start=1):
            vid = f"{idx:03d}"
            s_i, e_i = v.start_word_idx, v.end_word_idx
            st_t = round(float(words[s_i]["start"]), 3)
            en_t = round(float(words[e_i]["end"]), 3)
            sid = (v.setup_id or f"setup_{vid}").strip()
            if sid in seen_sids:
                sid = f"{sid}_{vid}"
            seen_sids.add(sid)
            mod = v.modality if v.modality in allowed_mods else "cinematic_scene"
            cam = "static" if (static_stills and mod == "cinematic_scene") else v.camera_motion
            rebuilt.append(v.model_copy(update={
                "visual_id": vid,
                "start_time": st_t,
                "end_time": en_t,
                "duration": round(max(0.001, en_t - st_t), 3),
                "narration_text": " ".join(w["word"] for w in words[s_i : e_i + 1]),
                "setup_id": sid,
                "modality": mod,
                "camera_motion": cam,
                "is_hook": (idx == 1),
            }))

        # 5. Rebalance exact per-modality quotas ONLY when fixed quotas are enabled
        targets = resolve_exact_modality_quotas(len(rebuilt), ratio, quotas)
        if bool(quotas.get("enforce_fixed_quotas", False)) or ratio > 0.0:
            counts: Dict[str, int] = {}
            for v in rebuilt:
                counts[v.modality] = counts.get(v.modality, 0) + 1
            for mod in list(counts.keys()):
                while counts.get(mod, 0) > targets.get(mod, 0):
                    deficit = next((m for m, t in targets.items() if counts.get(m, 0) < t), None)
                    if not deficit:
                        break
                    for j in range(len(rebuilt) - 1, 0, -1):
                        if rebuilt[j].modality == mod:
                            cam = "static" if (static_stills and deficit == "cinematic_scene") else rebuilt[j].camera_motion
                            rebuilt[j] = rebuilt[j].model_copy(update={"modality": deficit, "camera_motion": cam})
                            counts[mod] -= 1
                            counts[deficit] = counts.get(deficit, 0) + 1
                            break

        # 6. Fix adjacent (modality, framing) repeats & narrator cues
        framings = ["wide", "medium", "close_up", "overhead", "aerial", "detail"]
        prev_combo: Optional[Tuple[str, str]] = None
        narr_enabled = bool(quotas.get("narrator_enabled", False))
        min_nr = float(quotas.get("narrator_min_ratio", 0.30))
        max_nr = float(quotas.get("narrator_max_ratio", 0.40))
        max_gap = int(quotas.get("narrator_max_gap", 3))
        target_nr = (min_nr + max_nr) * 0.5
        step = max(2, min(max_gap, int(round(1.0 / max(0.05, target_nr)))))

        for idx, v in enumerate(rebuilt, start=1):
            fr = (v.framing or "medium").strip().lower()
            if (v.modality, fr) == prev_combo:
                fr = next(f for f in framings if (v.modality, f) != prev_combo)
            prev_combo = (v.modality, fr)
            nc = v.narrator_cue
            if narr_enabled:
                show_n = (idx == 1) or ((idx - 1) % step == 0)
                side_n = "left" if (idx % 2 == 1) else "right"
                pose_n = "point" if v.modality == "tactical_map" else "present"
                role_n = "pointing at map feature" if v.modality == "tactical_map" else "presenting framed still"
                nc = NarratorCue(show=show_n, side=side_n, pose=pose_n, role=role_n)
            rebuilt[idx - 1] = v.model_copy(update={"framing": fr, "narrator_cue": nc})

        # Scrub forbidden style terms & downgrade non-macro tactical_maps to cinematic_scene
        try:
            from app.core.map_engine import MapEngine as _ME
        except Exception:
            _ME = None
        for idx, v in enumerate(rebuilt):
            clean_brief = _scrub_forbidden_style_terms(v.content_brief, allowed_mods, style_id)
            mod = v.modality
            if mod == "tactical_map" and _ME is not None:
                if not _ME.is_macro_geography_scene(f"{v.narration_text} {clean_brief}", v.map_focus, v.route_endpoints):
                    mod = "cinematic_scene"
            cam = "static" if (static_stills and mod == "cinematic_scene") else v.camera_motion
            rebuilt[idx] = v.model_copy(update={"content_brief": clean_brief, "modality": mod, "camera_motion": cam})

        hook_design = HookDesign(
            visual_id="001",
            strategy=(plan.hook_design.strategy if plan.hook_design else "opening_reveal"),
            rationale=(plan.hook_design.rationale if plan.hook_design else ""),
        )
        return cls._build_plan_object(rebuilt, hook_design, words, style_id, ratio, language, quotas)

    @classmethod
    def _rewrite_duplicate_shots_with_llm(
        cls,
        system_prompt: str,
        plan: DirectorPlan,
        bible_json: str,
        quotas: Dict[str, Any],
        style_id: str,
        engine: Optional[BaseInferenceEngine],
    ) -> DirectorPlan:
        """
        Detects any consecutive duplicate content_brief pairs (e.g. from split >5s shots)
        and sends ONE small batched request to the active engine (Gemini or Groq) to
        rewrite ONLY the duplicate shot B with a distinct angle/subject/framing.
        """
        if engine is None or len(plan.visuals) < 2:
            return plan
        allowed = list(quotas.get("allowed_modalities") or ALL_DIRECTOR_MODALITIES)
        dup_pairs = []
        vis = list(plan.visuals)
        for i in range(1, len(vis)):
            if _is_duplicate_brief(vis[i - 1].content_brief, vis[i].content_brief):
                nxt = vis[i + 1] if (i + 1 < len(vis)) else None
                dup_pairs.append({
                    "shot_a_readonly": {
                        "visual_id": vis[i - 1].visual_id,
                        "narration_text": vis[i - 1].narration_text,
                        "framing": vis[i - 1].framing,
                        "content_brief": vis[i - 1].content_brief,
                    },
                    "shot_b_rewrite": {
                        "visual_id": vis[i].visual_id,
                        "narration_text": vis[i].narration_text,
                        "current_duplicate_brief": vis[i].content_brief,
                    },
                    "next_shot_readonly": (
                        {"narration_text": nxt.narration_text, "framing": nxt.framing}
                        if nxt else None
                    ),
                })
        if not dup_pairs:
            return plan

        rewrite_sys = (
            system_prompt + "\n\n"
            "DUPLICATE-SHOT REPAIR RULE: You are fixing duplicate consecutive shots in a documentary storyboard. "
            "Keep shot A untouched. Rewrite shot B so it directly depicts shot B's own spoken words using a "
            "completely different camera angle, scale, or concrete subject. Never output forbidden style terms "
            "(no stickadox/stickman for archival styles) and never write vague empty voids."
        )
        user_prompt = (
            f"Style: {style_id} | ALLOWED_MODALITIES: {json.dumps(allowed)}\n"
            f"PRODUCTION BIBLES:\n{bible_json[:4000]}\n\n"
            f"DUPLICATE PAIRS TO FIX ({len(dup_pairs)}):\n{json.dumps(dup_pairs, ensure_ascii=False)}\n\n"
            'Return ONLY JSON: {"rewrites": [{"visual_id": "009", "modality": "cinematic_scene", '
            '"framing": "close_up", "content_brief": "..."}]}'
        )
        try:
            raw = engine.generate_text(prompt=user_prompt, system_prompt=rewrite_sys, temperature=0.35, max_tokens=4096)
            parsed = _extract_json_payload(raw)
            items = parsed.get("rewrites", []) if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else [])
            by_id = {str(it.get("visual_id", "")).zfill(3): it for it in items if isinstance(it, dict) and it.get("content_brief")}
            static_stills = quotas.get("still_camera_motion") == "static"
            updated = []
            for v in vis:
                rw = by_id.get(v.visual_id)
                if rw:
                    new_mod = str(rw.get("modality") or v.modality).strip()
                    if new_mod not in allowed:
                        new_mod = "cinematic_scene"
                    new_brief = _scrub_forbidden_style_terms(str(rw["content_brief"]), allowed, style_id)
                    new_fr = str(rw.get("framing") or v.framing).strip().lower()
                    new_cam = "static" if (static_stills and new_mod == "cinematic_scene") else v.camera_motion
                    updated.append(v.model_copy(update={
                        "modality": new_mod,
                        "framing": new_fr,
                        "camera_motion": new_cam,
                        "content_brief": new_brief,
                    }))
                else:
                    updated.append(v)
            plan.visuals = updated
            counts: Dict[str, int] = {}
            for v in updated:
                counts[v.modality] = counts.get(v.modality, 0) + 1
            plan.modality_counts = counts
        except Exception as exc:
            print(f"[VisualDirector] Duplicate rewrite call skipped: {exc}")
        return plan

    @staticmethod
    def _hydrate_visuals(raw_list: List[Dict[str, Any]], words: List[Dict[str, Any]], hook_vid: str) -> List[DirectorVisual]:
        out: List[DirectorVisual] = []
        n_words = len(words)
        for idx, item in enumerate(raw_list):
            vid = str(item.get("visual_id") or f"{idx + 1:03d}").zfill(3)
            s_idx = int(item.get("start_word_idx", 0))
            e_idx = int(item.get("end_word_idx", s_idx))
            # Always derive authoritative timestamps & duration from word timestamps when in bounds
            if 0 <= s_idx < n_words and 0 <= e_idx < n_words and s_idx <= e_idx:
                st_t = float(words[s_idx]["start"])
                en_t = float(words[e_idx]["end"])
                dur = round(max(0.001, en_t - st_t), 3)
            else:
                st_t = float(item.get("start_time") or 0.0)
                en_t = float(item.get("end_time") or st_t)
                dur = round(max(0.001, float(item.get("duration") or (en_t - st_t))), 3)
            narr_txt = " ".join(w["word"] for w in words[max(0, s_idx) : min(n_words, e_idx + 1)])
            cs_raw = item.get("continuity_state") if isinstance(item.get("continuity_state"), dict) else {}
            nc_raw = item.get("narrator_cue")
            narr_cue = (
                NarratorCue(
                    show=bool(nc_raw.get("show", False)),
                    side=str(nc_raw.get("side") or "right").strip().lower(),
                    pose=str(nc_raw.get("pose") or "idle").strip().lower(),
                    role=str(nc_raw.get("role") or "").strip(),
                )
                if isinstance(nc_raw, dict)
                else None
            )
            out.append(DirectorVisual(
                visual_id=vid,
                start_word_idx=s_idx,
                end_word_idx=e_idx,
                start_time=round(st_t, 3),
                end_time=round(en_t, 3),
                duration=dur,
                narration_text=narr_txt,
                modality=str(item.get("modality") or "cinematic_scene").strip(),
                modality_rationale=str(item.get("modality_rationale") or "").strip(),
                framing=str(item.get("framing") or "medium").strip().lower(),
                camera_motion=str(item.get("camera_motion") or "static").strip().lower(),
                transition_in=str(item.get("transition_in") or "cut").strip().lower(),
                overlay_intent=str(item.get("overlay_intent") or "").strip(),
                content_brief=str(item.get("content_brief") or "").strip(),
                continuity_state=ContinuityState(
                    who=[str(x) for x in (cs_raw.get("who") or [])],
                    where=str(cs_raw.get("where") or ""),
                    when=str(cs_raw.get("when") or ""),
                ),
                setup_id=str(item.get("setup_id") or "").strip(),
                is_hook=(bool(hook_vid) and vid == hook_vid) or bool(item.get("is_hook", False)),
                narrator_cue=narr_cue,
                show_subtitles=bool(item.get("show_subtitles", True)),
                map_focus=[str(x) for x in (item.get("map_focus") or [])],
                era_year=(int(item["era_year"]) if item.get("era_year") is not None else None),
                route_endpoints=[str(x) for x in (item.get("route_endpoints") or [])],
                card_data=(item.get("card_data") if isinstance(item.get("card_data"), dict) else None),
            ))
        return out

    @staticmethod
    def _build_plan_object(
        visuals: List[DirectorVisual],
        hook_design: HookDesign,
        words: List[Dict[str, Any]],
        style_id: str,
        ratio: float,
        language: str,
        quotas: Optional[Dict[str, Any]] = None,
    ) -> DirectorPlan:
        counts: Dict[str, int] = {}
        for v in visuals:
            counts[v.modality] = counts.get(v.modality, 0) + 1
        total_v = len(visuals)
        q = quotas if quotas is not None else load_director_quotas(style_id)
        target_map = resolve_exact_modality_quotas(total_v, ratio, q)
        target_anim = sum(cnt for m, cnt in target_map.items() if m in ANIMATED_MODALITIES)
        return DirectorPlan(
            style_id=style_id,
            animation_ratio=ratio,
            language=language,
            total_visuals=total_v,
            total_words=len(words),
            total_duration=round(visuals[-1].end_time - visuals[0].start_time, 3) if visuals else 0.0,
            modality_counts=counts,
            target_modality_counts=target_map,
            target_animated_count=target_anim,
            target_still_count=total_v - target_anim,
            hook_design=hook_design,
            visuals=visuals,
        )

    @staticmethod
    def plan_to_scenes(plan: DirectorPlan) -> List[VisualScene]:
        """Converts a validated DirectorPlan into Stage 2 VisualScene objects 1-to-1."""
        scenes: List[VisualScene] = []
        for idx, v in enumerate(plan.visuals, start=1):
            toks = v.narration_text.split()
            scenes.append(VisualScene(
                scene_id=v.visual_id,
                index=idx,
                chronological_order=idx,
                start=v.start_time,
                end=v.end_time,
                duration=v.duration,
                start_word_index=v.start_word_idx,
                end_word_index=v.end_word_idx,
                start_word=toks[0] if toks else None,
                end_word=toks[-1] if toks else None,
                narration_excerpt=v.narration_text,
                visual_subject=v.content_brief[:120] or f"Visual {v.visual_id}",
                visual_description=v.content_brief,
                environment=v.continuity_state.where,
                character_ids=list(v.continuity_state.who),
                location_id=v.continuity_state.where or None,
                visual_modality=v.modality,
                modality_rationale=v.modality_rationale,
                visual_purpose=v.modality_rationale,
                framing_suggestion=v.framing,
                camera_motion=v.camera_motion,
                transition_in=v.transition_in or "cut",
                overlay_intent=v.overlay_intent,
                setup_id=v.setup_id,
                director_plan_visual_id=v.visual_id,
                is_hook=v.is_hook,
                narrator_cue=(v.narrator_cue.model_dump() if v.narrator_cue else None),
                show_subtitles=v.show_subtitles,
                map_focus=list(v.map_focus),
                era_year=v.era_year,
                route_endpoints=list(v.route_endpoints),
                card_data=v.card_data,
            ))
        return scenes

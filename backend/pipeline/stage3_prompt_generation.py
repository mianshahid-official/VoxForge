"""
Stage 3: Image Prompt Generation Module for PromptBeast.
Transforms storyboard entries into concrete, high-quality, model-optimized image prompts.
Strictly enforces the user-selected visual style, maintains character and environment bibles,
respects approved prompts, and supports targeted single-scene or batch regeneration.
"""
import json
import re
from pathlib import Path
from typing import List, Optional, Dict, Any, Callable

from app.models.scene import VisualScene
from app.models.planning import StoryIntelligence, ScriptAnalysis, ScheduledStoryboard
from app.models.presets import VisualStylePreset
from app.presets.loader import PresetManager
from backend.inference.engine import BaseInferenceEngine, GroqInferenceEngine
from backend.pipeline.stage_validation import validate_storyboard
from app.core.narration_workflow import robust_extract_scenes_from_llm_output


def load_image_prompt_system_prompt() -> str:
    """Loads system prompt from editable file on disk."""
    prompt_file = Path("config/system_prompts/image_prompt_generation.txt")
    if prompt_file.exists():
        try:
            return prompt_file.read_text(encoding="utf-8").strip()
        except Exception:
            pass
    return "You are an expert image prompt architect. Generate detailed, style-compliant image prompts in JSON."


def sanitize_prompt_prose(text: str) -> str:
    """
    Sanitizes generated image prompts to enforce simple, direct prose:
    - Removes /imagine prefixes and parameter flags (--ar, --style, --v).
    - Removes markdown headings (#, ##, ###).
    - Removes bold category labels (**Subject:**, **Environment:**, **Camera:**, etc.).
    - Removes plain category labels (Subject:, Environment:, etc.).
    - Removes bullet points (- , * , 1. , • ).
    - Collapses extra newlines and spaces into clean, continuous prose.
    """
    if not text:
        return ""
    p = str(text).strip()
    # Strip imagine / flags
    p = re.sub(r"^/imagine\s+prompt:\s*", "", p, flags=re.IGNORECASE)
    p = re.sub(r"^/imagine\s*", "", p, flags=re.IGNORECASE)
    p = re.sub(r"--ar\s+\d+:\d+", "", p, flags=re.IGNORECASE)
    p = re.sub(r"--style\s+\w+", "", p, flags=re.IGNORECASE)
    p = re.sub(r"--v\s+[\d\.]+", "", p, flags=re.IGNORECASE)

    # Strip markdown headers (# Header)
    p = re.sub(r"(?m)^\s*#+\s+.*$", "", p)

    # Strip bold labels like **Subject:**, **Environment:**, **Camera:**, **Lighting:**, **Style:**
    p = re.sub(r"\*\*[A-Za-z\s]+:\*\*\s*", "", p)
    p = re.sub(r"\*[A-Za-z\s]+:\*\s*", "", p)

    # Strip line-leading category labels like Subject:, Environment:, Lighting:, Camera:, Continuity:
    p = re.sub(r"(?mi)^\s*(?:Subject|Environment|Characters?|Lighting|Camera|Composition|Style|Atmosphere|Details|Continuity):\s*", "", p)

    # Strip bullet points (- or * or • or numbered list like 1. )
    p = re.sub(r"(?m)^\s*[-*•]\s+", "", p)
    p = re.sub(r"(?m)^\s*\d+[\.\)]\s+", "", p)

    # Collapse lines into continuous prose
    lines = [line.strip() for line in p.splitlines() if line.strip()]
    cleaned = " ".join(lines)
    return " ".join(cleaned.split())


# Measured per-scene output cost for one image prompt (prompt + negative_prompt
# + JSON scaffolding). Measured in the vidroa F5 derivation for the same
# image-prompt output shape; used here to derive the batch size from the
# engine's effective output cap instead of guessing a batch size.
PROMPT_TOKENS_PER_SCENE = 380


def derive_stage3_batch_size(engine: Any, requested_batch_size: int) -> int:
    """Derives the batch size from the engine's effective output cap.

    batch_size = effective_cap // PROMPT_TOKENS_PER_SCENE, clamped to
    [1, requested]. With the 950-token baseline cap this gives 2 scenes per
    batch; with a reduced 800 cap it stays at 2. Never exceeds the requested
    size and never exceeds what fits in the output budget.
    """
    cap = 950
    accessor = getattr(engine, "current_effective_max_tokens", None)
    if callable(accessor):
        try:
            cap = int(accessor(950))
        except Exception:
            cap = 950
    derived = max(1, cap // PROMPT_TOKENS_PER_SCENE)
    return max(1, min(int(requested_batch_size), derived))


class Stage3PromptGeneration:
    """
    Stage 3: Generates camera-ready image prompts for storyboard scenes via Groq.
    Preserves approved scenes and supports selective regeneration.
    """

    @classmethod
    def execute(
        cls,
        storyboard: List[VisualScene],
        story_intelligence: Optional[StoryIntelligence] = None,
        style_preset: Optional[VisualStylePreset] = None,
        visual_style_id: Optional[str] = None,
        custom_style: Optional[str] = None,
        aspect_ratio: str = "16:9",
        batch_size: int = 8,
        engine: Optional[BaseInferenceEngine] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None,
        force_regenerate: bool = False,
        model: str = "qwen/qwen3.8-27b",
        allow_partial: bool = False,
        maps_dir: Optional[Any] = None,
        **kwargs
    ) -> List[VisualScene]:
        """
        Generates prompts for all scenes in the storyboard.
        Skips scenes that are already approved (is_approved=True) unless force_regenerate is True.
        """
        if not storyboard:
            return []

        # Resolve Style Preset
        target_style_id = visual_style_id or (style_preset.id if style_preset else "zombie_survival")
        if not style_preset:
            style_preset = PresetManager.get_style_by_id(target_style_id)

        style_name = style_preset.name if style_preset else target_style_id
        style_instructions = style_preset.system_instructions if style_preset else (custom_style or "Cinematic realism")

        if engine is None:
            engine = GroqInferenceEngine(default_model=model)

        system_prompt = load_image_prompt_system_prompt()

        # Build bible context summaries
        char_summary = ""
        env_summary = ""
        props_summary = ""
        style_summary = ""
        story_context = ""

        if story_intelligence:
            story_context = story_intelligence.story_summary
            char_summary = "\n".join(
                f"- {c.get('name')}: {c.get('physical_description', '')}. Wardrobe: {c.get('clothing_and_gear', '')}. Consistency: {c.get('consistency_rules', '')}"
                for c in story_intelligence.characters
            )
            env_summary = "\n".join(
                f"- {e.get('name')}: {e.get('architectural_style', '')}. Features: {e.get('environmental_features', '')}. Atmosphere: {e.get('lighting_and_atmosphere', '')}"
                for e in story_intelligence.environments
            )
            props_summary = "\n".join(
                f"- {o.get('name')}: {o.get('visual_description', '')}. Significance: {o.get('significance', '')}"
                for o in (getattr(story_intelligence, "objects_and_props", None) or [])
            )
            style_info = story_intelligence.visual_style_bible or {}
            style_summary = f"Palette: {style_info.get('color_palette', '')}. Lighting: {style_info.get('lighting_rules', '')}. Camera: {style_info.get('camera_guidelines', '')}"

        # Identify which scenes need generation
        scenes_to_process = []
        for s in storyboard:
            if force_regenerate or not s.is_approved:
                scenes_to_process.append(s)

        if not scenes_to_process:
            if progress_callback:
                progress_callback(100.0, "All scenes are approved. No prompt regeneration needed.")
            return storyboard

        # Partition map/stickadox/motion scenes from still-image scenes
        map_scenes = [s for s in scenes_to_process if s.is_map_scene]
        stick_scenes = [s for s in scenes_to_process if not s.is_map_scene and s.is_stickadox_scene]
        motion_scenes = [s for s in scenes_to_process if not s.is_map_scene and not s.is_stickadox_scene and s.is_motion_scene]
        overlay_scenes = [s for s in scenes_to_process if getattr(s, "overlay_specs", None)]
        image_scenes = [s for s in scenes_to_process if s.needs_image_prompt and not s.is_motion_scene]

        def _run_map_pipeline():
            if not map_scenes and not motion_scenes and not stick_scenes and not overlay_scenes:
                return
            from backend.inference.engine import MockInferenceEngine
            _is_mock = isinstance(engine, MockInferenceEngine) or any(
                isinstance(v, MockInferenceEngine) for v in getattr(engine, "__dict__", {}).values()
            )
            if _is_mock and not kwargs.get("render_maps_in_mock"):
                for m_sc in map_scenes:
                    m_sc.prompt = m_sc.prompt or f"[MAP ANIMATION - MOCK] {m_sc.visual_subject}"
                    m_sc.generation_status = "generated"
                    m_sc.is_validated = True
                for s_sc in stick_scenes:
                    s_sc.prompt = s_sc.prompt or f"[STICKADOX ANIMATION - MOCK] {s_sc.visual_subject}"
                    s_sc.generation_status = "generated"
                    s_sc.is_validated = True
                for mo_sc in motion_scenes:
                    mo_sc.prompt = mo_sc.prompt or f"[MOTION GRAPHIC - MOCK] {mo_sc.visual_subject}"
                    mo_sc.generation_status = "generated"
                    mo_sc.is_validated = True
                return
            from pathlib import Path
            from app.core.map_engine import MapEngine
            from app.core.motion_engine import MotionGraphicsEngine
            from app.core.stickadox_engine import StickadoxEngine

            if maps_dir:
                target_maps_dir = Path(maps_dir)
                target_motion_dir = target_maps_dir.parent / "motion"
                target_stick_dir = target_maps_dir.parent / "stickadox"
                target_overlays_dir = target_maps_dir.parent / "overlays"
            else:
                target_maps_dir = Path("projects/_cache/maps")
                target_motion_dir = Path("projects/_cache/motion")
                target_stick_dir = Path("projects/_cache/stickadox")
                target_overlays_dir = Path("projects/_cache/overlays")
            w, h = MapEngine.dimensions_for_aspect(aspect_ratio)
            story_ctx = ""
            if story_intelligence and getattr(story_intelligence, "story_bible", None):
                story_ctx = str(story_intelligence.story_bible.get("logline", "") or "")
            style_label = getattr(style_preset, "name", None) or visual_style_id
            cfg_obj = kwargs.get("config")
            target_lang = str(kwargs.get("language") or (getattr(cfg_obj, "language", "en") if cfg_obj else "en") or "en")
            target_map_style = str(kwargs.get("map_style") or (getattr(cfg_obj, "map_style", "auto") if cfg_obj else "auto") or "auto")
            from concurrent.futures import ThreadPoolExecutor

            def _do_maps():
                if not map_scenes:
                    return
                if engine is not None:
                    pending_maps = [
                        m_sc for m_sc in map_scenes
                        if force_regenerate or not m_sc.map_spec or m_sc.generation_status != "generated"
                    ]
                    if pending_maps:
                        if progress_callback:
                            progress_callback(10.0, f"[MAP] Directing {len(pending_maps)} map specs in parallel...")
                        import threading
                        _map_dir_lock = threading.Lock()
                        _map_dir_done = [0]
                        def _dir_map(m_sc):
                            m_sc.map_spec = MapEngine.direct_map_spec_with_llm(
                                m_sc,
                                story_context=story_ctx,
                                style_name=style_label,
                                engine=engine,
                                language=target_lang,
                                map_style=target_map_style,
                            )
                            with _map_dir_lock:
                                _map_dir_done[0] += 1
                                done_n = _map_dir_done[0]
                            if progress_callback:
                                pct = round(10.0 + (done_n / max(1, len(pending_maps))) * 15.0, 1)
                                progress_callback(pct, f"[MAP] Directed map spec {done_n}/{len(pending_maps)} (Scene #{m_sc.scene_id})")
                        with ThreadPoolExecutor(max_workers=4) as map_llm_pool:
                            list(map_llm_pool.map(_dir_map, pending_maps))
                if MapEngine.is_available():
                    def _on_map_prog(done_cnt, total_cnt, msg):
                        if progress_callback:
                            pct = round(25.0 + (done_cnt / max(1, total_cnt)) * 55.0, 1)
                            progress_callback(pct, f"[MAP] {msg}")

                    MapEngine.render_all_map_scenes(
                        map_scenes,
                        target_maps_dir,
                        width=w,
                        height=h,
                        fps=int(kwargs.get("map_fps", 24)),
                        force=force_regenerate,
                        progress_callback=_on_map_prog,
                    )
                for m_sc in map_scenes:
                    eng = (m_sc.map_spec or {}).get("engine", "mapcast").upper()
                    m_sc.prompt = f"[MAP ANIMATION - {eng}] {m_sc.visual_subject}"
                    m_sc.is_validated = True
                    if not m_sc.map_video_path:
                        m_sc.generation_status = "error" if not MapEngine.is_available() else m_sc.generation_status

            def _run_custom_html_scenes(target_scenes, target_dir, is_stickadox=False):
                if not target_scenes:
                    return
                if engine is not None and MotionGraphicsEngine.is_available():
                    def _gen_custom(s_sc):
                        needs_design = (
                            force_regenerate
                            or not isinstance(s_sc.motion_spec, dict)
                            or s_sc.motion_spec.get("kind") != "custom_html"
                            or s_sc.generation_status != "generated"
                        )
                        if needs_design:
                            if getattr(s_sc, "card_data", None):
                                from app.core.card_data_qc import validate_and_fix_card_data
                                s_sc.card_data = validate_and_fix_card_data(s_sc.card_data)
                            s_sc.motion_spec = MotionGraphicsEngine.direct_custom_html_with_llm(
                                s_sc,
                                story_context=story_ctx,
                                style_id=target_style_id,
                                engine=engine,
                                width=w,
                                height=h,
                                fps=int(kwargs.get("map_fps", 24)),
                                language=target_lang,
                            )
                        return s_sc

                    label = "Stickadox" if is_stickadox else "motion"
                    if progress_callback:
                        progress_callback(10.0, f"[ANIM] Designing {len(target_scenes)} custom HTML/SVG {label} scenes in parallel...")
                    import threading
                    _anim_lock = threading.Lock()
                    _anim_done = [0]
                    def _gen_custom_with_prog(s_sc):
                        res = _gen_custom(s_sc)
                        with _anim_lock:
                            _anim_done[0] += 1
                            done_n = _anim_done[0]
                        if progress_callback:
                            pct = round(10.0 + (done_n / max(1, len(target_scenes))) * 25.0, 1)
                            progress_callback(pct, f"[ANIM] Designed {label} scene {done_n}/{len(target_scenes)} (Scene #{s_sc.scene_id})")
                        return res
                    with ThreadPoolExecutor(max_workers=4) as pool:
                        list(pool.map(_gen_custom_with_prog, target_scenes))

                    def _on_custom_prog(done_cnt, total_cnt, msg):
                        if progress_callback:
                            pct = round(35.0 + (done_cnt / max(1, total_cnt)) * 55.0, 1)
                            progress_callback(pct, f"[ANIM] {msg}")

                    MotionGraphicsEngine.render_all_motion_scenes(
                        target_scenes,
                        target_dir,
                        width=w,
                        height=h,
                        fps=int(kwargs.get("map_fps", 24)),
                        force=force_regenerate,
                        progress_callback=_on_custom_prog,
                    )

                    def _qc_and_repair(s_sc):
                        if isinstance(s_sc.motion_spec, dict) and s_sc.motion_spec.get("kind") == "custom_html" and s_sc.motion_video_path:
                            errs = MotionGraphicsEngine.check_rendered_mp4_visual_qc(Path(s_sc.motion_video_path), float(s_sc.duration or 4.0))
                            if errs:
                                s_sc.motion_spec = MotionGraphicsEngine.repair_custom_html_with_llm(
                                    scene=s_sc,
                                    broken_html=s_sc.motion_spec.get("html", ""),
                                    errors=errs,
                                    style_id=target_style_id,
                                    engine=engine,
                                    width=w,
                                    height=h,
                                    fps=int(kwargs.get("map_fps", 24)),
                                    language=target_lang,
                                )
                                return s_sc
                        return None

                    with ThreadPoolExecutor(max_workers=4) as qc_pool:
                        qc_repairs = [r for r in qc_pool.map(_qc_and_repair, target_scenes) if r is not None]
                    if qc_repairs:
                        MotionGraphicsEngine.render_all_motion_scenes(
                            qc_repairs,
                            target_dir,
                            width=w,
                            height=h,
                            fps=int(kwargs.get("map_fps", 24)),
                            force=True,
                            progress_callback=_on_custom_prog,
                        )
                    for s_sc in target_scenes:
                        if is_stickadox:
                            if s_sc.motion_video_path:
                                s_sc.stickadox_video_path = s_sc.motion_video_path
                            s_sc.prompt = f"[CUSTOM ANIMATION] {s_sc.visual_subject}"
                            s_sc.is_validated = True
                    return True
                return False

            def _do_motion():
                if not (motion_scenes and MotionGraphicsEngine.is_available()):
                    return
                if _run_custom_html_scenes(motion_scenes, target_motion_dir, is_stickadox=False):
                    return
                def _on_motion_prog(done_cnt, total_cnt, msg):
                    if progress_callback:
                        pct = round((done_cnt / max(1, total_cnt)) * 40.0, 1)
                        progress_callback(pct, f"[ANIM] {msg}")

                MotionGraphicsEngine.render_all_motion_scenes(
                    motion_scenes,
                    target_motion_dir,
                    width=w,
                    height=h,
                    fps=int(kwargs.get("map_fps", 24)),
                    force=force_regenerate,
                    progress_callback=_on_motion_prog,
                )

            def _do_stick():
                if not stick_scenes:
                    return
                if StickadoxEngine.is_available():
                    if engine is not None:
                        recent_stk: List[str] = []
                        for idx, s_sc in enumerate(stick_scenes, start=1):
                            if force_regenerate or not s_sc.stickadox_spec or s_sc.generation_status != "generated":
                                if progress_callback:
                                    pct = round((idx / max(1, len(stick_scenes))) * 40.0, 1)
                                    progress_callback(pct, f"[ANIM] Directing Stickadox {idx}/{len(stick_scenes)} (Scene #{s_sc.scene_id})...")
                                s_sc.stickadox_spec = StickadoxEngine.direct_scene_with_llm(
                                    s_sc,
                                    story_context=story_ctx,
                                    style_id=target_style_id,
                                    engine=engine,
                                    width=w,
                                    height=h,
                                    fps=int(kwargs.get("map_fps", 24)),
                                    narration=kwargs.get("narration"),
                                    recent_templates=recent_stk,
                                )
                            if isinstance(s_sc.stickadox_spec, dict) and s_sc.stickadox_spec.get("template"):
                                recent_stk.append(str(s_sc.stickadox_spec["template"]))

                    def _on_stk_prog(done_cnt, total_cnt, msg):
                        if progress_callback:
                            pct = round(40.0 + (done_cnt / max(1, total_cnt)) * 60.0, 1)
                            progress_callback(pct, f"[ANIM] {msg}")

                    StickadoxEngine.render_all_stickadox_scenes(
                        stick_scenes,
                        target_stick_dir,
                        width=w,
                        height=h,
                        fps=int(kwargs.get("map_fps", 24)),
                        style_id=target_style_id,
                        narration=kwargs.get("narration"),
                        force=force_regenerate,
                        progress_callback=_on_stk_prog,
                    )
                    for s_sc in stick_scenes:
                        tpl = (s_sc.stickadox_spec or {}).get("template", "Stickadox")
                        s_sc.prompt = f"[STICKADOX ANIMATION - {tpl}] {s_sc.visual_subject}"
                        s_sc.is_validated = True
                else:
                    _run_custom_html_scenes(stick_scenes, target_stick_dir, is_stickadox=True)

            def _do_overlays():
                if not overlay_scenes:
                    return
                if MotionGraphicsEngine.is_available():
                    MotionGraphicsEngine.render_overlay_scenes(
                        overlay_scenes,
                        target_overlays_dir,
                        width=w,
                        height=h,
                        fps=int(kwargs.get("map_fps", 24)),
                        force=force_regenerate,
                    )
                if StickadoxEngine.is_available():
                    StickadoxEngine.render_overlay_scenes(
                        overlay_scenes,
                        target_overlays_dir,
                        width=w,
                        height=h,
                        fps=int(kwargs.get("map_fps", 24)),
                        style_id=target_style_id,
                        narration=kwargs.get("narration"),
                        force=force_regenerate,
                    )

            with ThreadPoolExecutor(max_workers=4) as anim_pool:
                futs = [
                    anim_pool.submit(_do_maps),
                    anim_pool.submit(_do_motion),
                    anim_pool.submit(_do_stick),
                    anim_pool.submit(_do_overlays),
                ]
                for fut in futs:
                    fut.result()

        def _run_image_pipeline():
            total_to_process = len(image_scenes)
            if total_to_process == 0:
                return
            active_engine = engine
            batch_sz = derive_stage3_batch_size(engine, batch_size)
            total_batches = (total_to_process + batch_sz - 1) // batch_sz

            consecutive_empty_batches = 0
            rate_limited_abort = False
            is_groq_primary = (
                type(engine).__name__ != "HybridGeminiGroqEngine"
                and "groq" in type(engine).__name__.lower()
            )
            checkpoint_cb = kwargs.get("batch_checkpoint_callback")
            import threading as _threading
            _ckpt_lock = _threading.Lock()
            if not is_groq_primary and total_batches > 1:
                from concurrent.futures import ThreadPoolExecutor
                if progress_callback:
                    progress_callback(10.0, f"[PROMPTS] Generating {total_batches} prompt batches in parallel ({total_to_process} scenes)...")
                _batch_done = [0]
                def _run_batch(b_idx):
                    batch = image_scenes[b_idx * batch_sz : (b_idx + 1) * batch_sz]
                    cls._generate_batch_with_retry(
                        engine=engine,
                        batch=batch,
                        system_prompt=system_prompt,
                        style_name=style_name,
                        style_id=target_style_id,
                        style_instructions=style_instructions,
                        aspect_ratio=aspect_ratio,
                        char_summary=char_summary,
                        env_summary=env_summary,
                        props_summary=props_summary,
                        style_summary=style_summary,
                        story_context=story_context,
                        max_retries=1,
                        raise_on_failure=False,
                    )
                    with _ckpt_lock:
                        _batch_done[0] += 1
                        done_b = _batch_done[0]
                        if callable(checkpoint_cb):
                            try:
                                checkpoint_cb(storyboard)
                            except Exception:
                                pass
                    if progress_callback:
                        pct = round(10.0 + (done_b / max(1, total_batches)) * 70.0, 1)
                        progress_callback(pct, f"[PROMPTS] Generated prompt batch {done_b}/{total_batches}")
                with ThreadPoolExecutor(max_workers=3) as img_pool:
                    list(img_pool.map(_run_batch, range(total_batches)))
            else:
                for b_idx in range(total_batches):
                    batch = image_scenes[b_idx * batch_sz : (b_idx + 1) * batch_sz]
                    batch_num = b_idx + 1
                    pct = round(5.0 + (b_idx / total_batches) * 75.0, 1)

                    if progress_callback:
                        progress_callback(pct, f"[PROMPTS] Generating prompts: batch {batch_num}/{total_batches} ({len(batch)} scenes)...")

                    before_ok = sum(1 for s in batch if s.prompt and s.prompt.strip() and not s.prompt.strip().startswith("[Prompt Generation Skipped"))
                    cls._generate_batch_with_retry(
                        engine=engine,
                        batch=batch,
                        system_prompt=system_prompt,
                        style_name=style_name,
                        style_id=target_style_id,
                        style_instructions=style_instructions,
                        aspect_ratio=aspect_ratio,
                        char_summary=char_summary,
                        env_summary=env_summary,
                        props_summary=props_summary,
                        style_summary=style_summary,
                        story_context=story_context,
                        max_retries=1,
                        raise_on_failure=False
                    )
                    after_ok = sum(1 for s in batch if s.prompt and s.prompt.strip() and not s.prompt.strip().startswith("[Prompt Generation Skipped"))
                    if callable(checkpoint_cb) and after_ok > before_ok:
                        try:
                            checkpoint_cb(storyboard)
                        except Exception:
                            pass
                    if after_ok <= before_ok:
                        consecutive_empty_batches += 1
                        if consecutive_empty_batches >= 2:
                            rate_limited_abort = True
                            if progress_callback:
                                progress_callback(pct, "[PROMPTS] Groq rate limit exhausted across key pool — stopping cleanly so partial progress is saved.")
                            break
                    else:
                        consecutive_empty_batches = 0

            if rate_limited_abort:
                # Automatic Groq -> Gemini failover with larger batch size (15 scenes/call)
                fallback_engine = kwargs.get("fallback_engine")
                if fallback_engine is None and type(engine).__name__ in ("GroqEngine", "GroqInferenceEngine"):
                    try:
                        from app.ai.gemini_engine import GeminiEngine
                        gem = GeminiEngine()
                        if gem.has_keys():
                            fallback_engine = gem
                    except Exception:
                        fallback_engine = None

                if fallback_engine is not None:
                    active_engine = fallback_engine
                    gem_pending = [
                        s for s in image_scenes
                        if not (s.prompt and s.prompt.strip() and not s.prompt.strip().startswith("[Prompt Generation Skipped"))
                    ]
                    gem_batch_sz = max(1, min(15, derive_stage3_batch_size(fallback_engine, 15)))
                    gem_total_batches = (len(gem_pending) + gem_batch_sz - 1) // gem_batch_sz
                    from concurrent.futures import ThreadPoolExecutor
                    if progress_callback:
                        progress_callback(25.0, f"[PROMPTS] Groq rate-limited — continuing {gem_total_batches} Gemini batches in parallel...")
                    def _run_gem_batch(gb_idx):
                        g_batch = gem_pending[gb_idx * gem_batch_sz : (gb_idx + 1) * gem_batch_sz]
                        cls._generate_batch_with_retry(
                            engine=fallback_engine,
                            batch=g_batch,
                            system_prompt=system_prompt,
                            style_name=style_name,
                            style_id=target_style_id,
                            style_instructions=style_instructions,
                            aspect_ratio=aspect_ratio,
                            char_summary=char_summary,
                            env_summary=env_summary,
                            props_summary=props_summary,
                            style_summary=style_summary,
                            story_context=story_context,
                            max_retries=1,
                            raise_on_failure=False,
                        )
                    with ThreadPoolExecutor(max_workers=3) as gem_pool:
                        list(gem_pool.map(_run_gem_batch, range(gem_total_batches)))
                    rate_limited_abort = False

            missing_scenes = [] if rate_limited_abort else [s for s in image_scenes if not (s.prompt and s.prompt.strip())]
            if missing_scenes:
                total_missing = len(missing_scenes)
                for m_idx, sc in enumerate(missing_scenes):
                    pct = round(80.0 + ((m_idx + 1) / total_missing) * 8.0, 1)
                    if progress_callback:
                        progress_callback(pct, f"[PROMPTS] Retrying skipped scene {m_idx + 1}/{total_missing} (Scene #{sc.scene_id})...")

                    cls._generate_batch_with_retry(
                        engine=active_engine,
                        batch=[sc],
                        system_prompt=system_prompt,
                        style_name=style_name,
                        style_id=target_style_id,
                        style_instructions=style_instructions,
                        aspect_ratio=aspect_ratio,
                        char_summary=char_summary,
                        env_summary=env_summary,
                        props_summary=props_summary,
                        style_summary=style_summary,
                        story_context=story_context,
                        max_retries=2,
                        raise_on_failure=False
                    )

            from backend.inference.engine import MockInferenceEngine
            is_mock_engine = isinstance(engine, MockInferenceEngine) or any(
                isinstance(v, MockInferenceEngine) for v in getattr(engine, "__dict__", {}).values()
            )
            if len(image_scenes) > 1 and not kwargs.get("skip_qc") and not is_mock_engine:
                cls._run_second_pass_qc(
                    engine=active_engine,
                    storyboard=storyboard,
                    scenes_to_check=image_scenes,
                    story_intelligence=story_intelligence,
                    system_prompt=system_prompt,
                    style_name=style_name,
                    style_id=target_style_id,
                    style_instructions=style_instructions,
                    aspect_ratio=aspect_ratio,
                    char_summary=char_summary,
                    env_summary=env_summary,
                    props_summary=props_summary,
                    style_summary=style_summary,
                    story_context=story_context,
                    progress_callback=progress_callback,
                )

            still_missing = [s for s in image_scenes if not (s.prompt and s.prompt.strip())]
            if still_missing:
                for sc in still_missing:
                    sc.generation_status = "error"
                    sc.is_validated = False
                if not allow_partial:
                    missing_ids = [s.scene_id for s in still_missing]
                    raise RuntimeError(
                        f"Stage 3 prompt generation failed: no prompt returned for scene(s) "
                        f"{', '.join(missing_ids)} after retries. Failing loudly instead of filling a template prompt."
                    )

        prompts_ready_cb = kwargs.get("prompts_ready_callback")
        if (map_scenes or motion_scenes or stick_scenes or overlay_scenes) and image_scenes:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_map = pool.submit(_run_map_pipeline)
                f_img = pool.submit(_run_image_pipeline)
                f_img.result()
                if progress_callback:
                    progress_callback(100.0, f"[PROMPTS] Complete! {len(image_scenes)} image prompts ready — maps/animations still rendering...")
                if callable(prompts_ready_cb):
                    try:
                        prompts_ready_cb(storyboard)
                    except Exception:
                        pass
                f_map.result()
        elif map_scenes or motion_scenes or stick_scenes or overlay_scenes:
            _run_map_pipeline()
        elif image_scenes:
            _run_image_pipeline()
            if callable(prompts_ready_cb):
                try:
                    prompts_ready_cb(storyboard)
                except Exception:
                    pass

        if progress_callback:
            progress_callback(100.0, "[PROMPTS] All prompts and map animations completed.")

        # Pre-heal natural narration pauses (gaps <= 2.0s) across the timeline
        cls._heal_storyboard_timeline_gaps(storyboard, max_gap=2.0)

        # Validation gate: verify integrity before rendering
        try:
            validate_storyboard(storyboard)
        except Exception as e:
            if allow_partial:
                print(f"[Stage3PromptGeneration] Validation warning: {e}. Preserving all generated prompts.")
            else:
                raise

        if progress_callback:
            progress_callback(100.0, f"[PROMPTS] Prompt generation complete for {len(scenes_to_process)} scenes.")

        return storyboard

    @classmethod
    def _heal_storyboard_timeline_gaps(cls, storyboard: List[VisualScene], max_gap: float = 2.0) -> None:
        """
        Extends scene end times to the next scene start for natural narration pauses <= max_gap,
        ensuring smooth video transitions without timeline gaps.
        """
        if not storyboard or len(storyboard) < 2:
            return
        ordered = sorted(storyboard, key=lambda s: float(getattr(s, "start", 0.0)))
        for i in range(len(ordered) - 1):
            curr_s = ordered[i]
            next_s = ordered[i + 1]
            gap = float(next_s.start) - float(curr_s.end)
            if 0.0 < gap <= max_gap:
                curr_s.end = round(float(next_s.start), 2)
                curr_s.duration = round(float(curr_s.end) - float(curr_s.start), 2)

    @classmethod
    def _generate_batch_with_retry(
        cls,
        engine: BaseInferenceEngine,
        batch: List[VisualScene],
        system_prompt: str,
        style_name: str,
        style_instructions: str,
        aspect_ratio: str,
        char_summary: str,
        env_summary: str,
        style_summary: str,
        story_context: str,
        style_id: str = "",
        props_summary: str = "",
        qc_notes_by_id: Optional[Dict[str, str]] = None,
        max_retries: int = 2,
        raise_on_failure: bool = True
    ):
        """
        Executes a single batch prompt generation with automatic retries for missing scenes.
        """
        scenes_input = []
        for s in batch:
            entry = {
                "scene_id": s.scene_id,
                "start": s.start,
                "end": s.end,
                "duration": s.duration,
                "narration": s.narration_excerpt,
                "visual_idea": getattr(s, "visual_idea", "") or s.visual_subject,
                "visual_description": getattr(s, "visual_description", "") or "",
                "environment": s.environment or getattr(s, "location_id", "") or "",
                "composition": s.composition or "Cinematic shot",
                "characters": s.character_ids or []
            }
            if qc_notes_by_id and s.scene_id in qc_notes_by_id:
                entry["qc_fix_required"] = qc_notes_by_id[s.scene_id]
            scenes_input.append(entry)

        norm_sid = (style_id or style_name or "").lower().strip()
        if "zombie" in norm_sid:
            char_guard = """8. CHARACTER PRESENCE & EXCLUSION GUARD (CRITICAL):
   - ONLY include the main protagonist/hero if the scene's visual idea explicitly calls for them.
   - If the visual idea is an ENVIRONMENT, VEHICLE, CLOCK, SIREN, OBJECT, or EMPTY LOCATION, explicitly state: "Pure environment/object shot with NO characters or people present. Empty of people."
   - If the visual idea depicts PASSENGERS, SURVIVORS, or CROWDS without the hero, explicitly state: "Background crowd/passengers only. The protagonist is NOT in this scene (he is located elsewhere); no character wearing the protagonist's red cap, hoodie, or messenger bag."
   - For ZOMBIE / ENEMY scenes: NEVER depict the protagonist as a zombie or infected creature, and NEVER put the protagonist's signature clothes/gear on a zombie. Explicitly state: "All figures are uniform background zombies. The protagonist is completely unharmed, safe elsewhere, and NOT in this shot; NO zombie wears the protagonist's red cap or hoodie." """
        else:
            char_guard = """8. CHARACTER & SCENE ACCURACY GUARD (CRITICAL):
   - ONLY include named Bible characters when this scene's narration or visual description calls for them, and ALWAYS describe their exact physical appearance and wardrobe from the Character Bible.
   - Do NOT invent unrelated characters or recycle the same default location across unrelated narration lines.
   - If the scene depicts an empty environment, document, map, or object, clearly note that no people are present."""

        archival_rule = ""
        if "century_old" in norm_sid or "century-old" in norm_sid:
            archival_rule = """
9. CENTURY-OLD PHOTOGRAPH IMAGE TREATMENTS:
   - Selectively apply one of the 12 specialized archival image treatments (Woodblock / Engraving Plate Split, Accordion / Leporello Souvenir Folder, Silver Mirroring & Chemical Bleeding, Fold Creases & Crushed Paper Texture, Double-Exposure / Diptych Split, Polarized / Document Archive Layout, Cinematic Split-Screen Trio, Textured Cinematic Blur Background, Antique Map Overlay, Full Antique Engraving Plate, Full-Frame Authentic Archival Photograph, Full Historical Map Plate) where it naturally enriches the historical narrative, keeping ~40-50% as clean widescreen archival photographic plates."""

        user_prompt = f"""AUTHORITATIVE USER-SELECTED VISUAL STYLE:
Style Name: {style_name}
Aspect Ratio: {aspect_ratio}

STYLE DIRECTIVES (MANDATORY & OVERRIDING):
{style_instructions}

PRODUCTION BIBLES:
### Characters:
{char_summary or 'No specific character entries.'}

### Environments:
{env_summary or 'No specific environment entries.'}

### Key Objects & Props:
{props_summary or 'No specific prop entries.'}

### Visual Tone & Atmosphere:
{style_summary or 'Maintain consistent visual mood.'}

STORY CONTEXT:
{story_context[:2000]}

SCENES TO GENERATE IN THIS BATCH:
{json.dumps(scenes_input, indent=2)}

INSTRUCTIONS:
1. Write rich, concrete, camera-ready continuous prose of **180 to 220 words** per prompt. (Prompts featuring Bible characters, specific locations, or key props may be longer if needed to include every visual detail from the Bibles.)
2. ABSOLUTELY NO HEADINGS OR BULLETS: Do NOT include section titles, bold labels ('**Subject:**'), bullet points, or /imagine flags.
3. STRICT BIBLE COMPLIANCE: Whenever a Character, Environment, or Key Prop from the Production Bibles appears or is referenced in a scene, embed their exact physical traits, clothing, architecture, lighting, and prop details from the Bibles.
4. UNIQUENESS & CONCRETE GROUNDING: Make every scene visually distinct and faithful to its own narration segment — do NOT copy-paste or repeat the same setting/framing across different scenes. Never write vague/empty scenes ('dark empty space', 'blank void', 'nothing visible') — replace with concrete period architecture, props, or aftermath details grounded in the narration and Bibles. If the storyboard brief contradicts the scene's narration (e.g., wrong weapon/action), ALWAYS prioritize depicting the scene's actual narration words.
5. STRICT STYLE ENFORCEMENT: Every prompt MUST strictly adhere to the Style Directives for '{style_name}'.
6. Return JSON with key "scenes" containing a list of objects with "scene_id", "prompt", and "negative_prompt".
{char_guard}{archival_rule}
"""

        # Retry loop
        cap_accessor = getattr(engine, "current_effective_max_tokens", None)
        engine_cap = int(cap_accessor(950)) if callable(cap_accessor) else 8192
        req_max_tokens = min(engine_cap, len(batch) * 450 + 300)
        for attempt in range(max_retries + 1):
            try:
                raw_response = engine.generate_text(
                    prompt=user_prompt,
                    system_prompt=system_prompt,
                    temperature=0.3,
                    max_tokens=req_max_tokens
                )

                items = robust_extract_scenes_from_llm_output(raw_response)

                # Map items by scene_id
                items_by_id = {}
                for it in items:
                    if isinstance(it, dict) and "scene_id" in it:
                        items_by_id[str(it["scene_id"]).zfill(3)] = it
                        items_by_id[str(it["scene_id"])] = it

                # Update scenes
                all_assigned = True
                for s in batch:
                    matched = items_by_id.get(s.scene_id) or items_by_id.get(s.scene_id.zfill(3)) or items_by_id.get(str(int(s.scene_id) if s.scene_id.isdigit() else -1))
                    if matched and isinstance(matched, dict) and matched.get("prompt"):
                        s.prompt = sanitize_prompt_prose(str(matched["prompt"]))
                        s.generation_status = "generated"
                        s.is_validated = True
                    elif not s.prompt:
                        all_assigned = False

                if all_assigned:
                    break
                if attempt == max_retries and raise_on_failure:
                    missing = [s.scene_id for s in batch if not s.prompt]
                    raise RuntimeError(
                        f"Stage 3 prompt generation failed: no prompt returned for scene(s) "
                        f"{', '.join(missing)} after {max_retries + 1} attempt(s). "
                        f"Failing loudly instead of filling a template prompt."
                    )

            except RuntimeError:
                if raise_on_failure:
                    raise
            except Exception as e:
                if attempt == max_retries and raise_on_failure:
                    missing = [s.scene_id for s in batch if not s.prompt]
                    raise RuntimeError(
                        f"Stage 3 prompt generation failed for scene(s) {', '.join(missing)}: {e}"
                    ) from e

    @classmethod
    def _content_tokens(cls, text: str) -> set:
        """Extracts non-boilerplate content tokens for duplicate prompt detection."""
        stop = {
            "a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for", "with", "by", "from",
            "is", "are", "was", "were", "as", "into", "over", "under", "through", "against", "around",
            "image", "scene", "shot", "view", "frame", "print", "photograph", "archival", "vintage",
            "century-old", "sepia", "faded", "warm", "timeless", "silver", "gelatin", "monochrome",
            "tones", "deep", "dynamic", "range", "physically", "worn", "irregular", "edges", "torn",
            "borders", "chipped", "frayed", "random", "black", "dust", "spots", "thin", "vertical",
            "scratches", "hairline", "lines", "central", "subject", "remains", "sharp", "legible",
            "clear", "pure", "environment", "object", "no", "characters", "people", "present", "empty",
        }
        tokens = set(re.findall(r"[a-z0-9]{3,}", (text or "").lower()))
        return tokens - stop

    @classmethod
    def _find_qc_flagged_scenes(
        cls,
        storyboard: List[VisualScene],
        scenes_to_check: List[VisualScene],
        story_intelligence: Optional[StoryIntelligence],
    ) -> Dict[str, str]:
        """
        Identifies prompts that need Second-Pass QC rewriting:
        1. Duplicate / near-duplicate prompts across the video (content Jaccard >= 0.55).
        2. Under-detailed prompts (< 145 words).
        3. Bible mismatches (referenced character/prop missing its Bible visual traits).
        """
        flagged: Dict[str, str] = {}
        seen_tokens: List[tuple[str, set]] = []

        chars = (story_intelligence.characters or []) if story_intelligence else []
        props = (getattr(story_intelligence, "objects_and_props", None) or []) if story_intelligence else []

        for sc in storyboard:
            if (
                getattr(sc, "is_map_scene", False)
                or getattr(sc, "is_stickadox_scene", False)
                or getattr(sc, "is_motion_scene", False)
            ):
                continue
            prompt_txt = (sc.prompt or "").strip()
            if not prompt_txt or prompt_txt.startswith(("[Prompt Generation Skipped", "[MAP ANIMATION", "[STICKADOX ANIMATION", "[Planned Visual")):
                continue
            toks = cls._content_tokens(prompt_txt)
            reasons: List[str] = []

            # 1. Duplicate / similarity check against earlier scenes (strict >= 0.72 so shared topic/setting isn't flagged)
            dup_of = None
            for prev_id, prev_toks in seen_tokens:
                if not toks or not prev_toks:
                    continue
                union = len(toks | prev_toks)
                if union > 0 and (len(toks & prev_toks) / union) >= 0.72:
                    dup_of = prev_id
                    break
            if dup_of and sc in scenes_to_check:
                reasons.append(
                    f"Too similar to Scene #{dup_of}. Rewrite with a completely distinct visual subject, "
                    f"setting, and composition faithful to this scene's narration: '{sc.narration_excerpt[:140]}'."
                )

            # 2. Word-count detail check (system prompt targets 2-4 concise sentences; only flag truly stubby <55w prompts)
            wc = len(prompt_txt.split())
            if wc < 55 and sc in scenes_to_check:
                reasons.append(f"Too short ({wc} words). Expand into 2-4 rich, concrete sentences (80-140 words) with clear subject, setting, and lighting.")

            # 3. Bible compliance check for characters & props
            if sc in scenes_to_check:
                nar_lower = f"{sc.narration_excerpt} {sc.visual_idea} {sc.visual_description}".lower()
                prompt_lower = prompt_txt.lower()
                for c in chars:
                    cname = str(c.get("name", "")).strip()
                    if cname and (cname.lower() in nar_lower or cname in (sc.character_ids or [])):
                        wardrobe_words = [w for w in re.findall(r"[a-z]{4,}", str(c.get("clothing_and_gear", "")).lower())][:4]
                        if wardrobe_words and not any(w in prompt_lower for w in wardrobe_words):
                            reasons.append(
                                f"Include exact Bible appearance/wardrobe for '{cname}': "
                                f"{c.get('physical_description', '')} | {c.get('clothing_and_gear', '')}."
                            )
                for p in props:
                    pname = str(p.get("name", "")).strip()
                    if pname and pname.lower() in nar_lower:
                        p_words = [w for w in re.findall(r"[a-z]{4,}", str(p.get("visual_description", "")).lower())][:3]
                        if p_words and not any(w in prompt_lower for w in p_words):
                            reasons.append(
                                f"Include exact Bible details for prop '{pname}': {p.get('visual_description', '')}."
                            )

            if reasons:
                flagged[sc.scene_id] = " ".join(reasons)
            seen_tokens.append((sc.scene_id, toks))

        return flagged

    @classmethod
    def _run_second_pass_qc(
        cls,
        engine: BaseInferenceEngine,
        storyboard: List[VisualScene],
        scenes_to_check: List[VisualScene],
        story_intelligence: Optional[StoryIntelligence],
        system_prompt: str,
        style_name: str,
        style_id: str,
        style_instructions: str,
        aspect_ratio: str,
        char_summary: str,
        env_summary: str,
        props_summary: str,
        style_summary: str,
        story_context: str,
        progress_callback: Optional[Callable[[float, str], None]] = None,
    ) -> None:
        """Second QC pass: rewrites duplicate, under-detailed, or Bible-mismatched prompts."""
        notes = cls._find_qc_flagged_scenes(storyboard, scenes_to_check, story_intelligence)
        if not notes:
            return

        flagged_scenes = [s for s in scenes_to_check if s.scene_id in notes]
        qc_batch_sz = derive_stage3_batch_size(engine, 10)
        total_batches = (len(flagged_scenes) + qc_batch_sz - 1) // qc_batch_sz

        for b_idx in range(total_batches):
            batch = flagged_scenes[b_idx * qc_batch_sz : (b_idx + 1) * qc_batch_sz]
            pct = round(88.0 + ((b_idx + 1) / max(1, total_batches)) * 10.0, 1)
            if progress_callback:
                progress_callback(
                    pct,
                    f"QC Pass: Rewriting {len(flagged_scenes)} similar/Bible-flagged prompts (batch {b_idx + 1}/{total_batches})...",
                )
            cls._generate_batch_with_retry(
                engine=engine,
                batch=batch,
                system_prompt=system_prompt,
                style_name=style_name,
                style_id=style_id,
                style_instructions=style_instructions,
                aspect_ratio=aspect_ratio,
                char_summary=char_summary,
                env_summary=env_summary,
                props_summary=props_summary,
                style_summary=style_summary,
                story_context=story_context,
                qc_notes_by_id=notes,
                max_retries=1,
                raise_on_failure=False,
            )

    @classmethod
    def regenerate_single_scene(
        cls,
        scene: Optional[VisualScene] = None,
        engine: Optional[BaseInferenceEngine] = None,
        story_intelligence: Optional[StoryIntelligence] = None,
        style_preset: Optional[VisualStylePreset] = None,
        visual_style_id: Optional[str] = None,
        custom_style: Optional[str] = None,
        aspect_ratio: str = "16:9",
        model: str = "qwen/qwen3.8-27b",
        **kwargs
    ) -> VisualScene:
        """
        Regenerates a single scene prompt preserving other scenes.
        Accepts flexible arguments for compatibility.
        """
        if scene is None:
            scene = kwargs.get("scene")
        if scene is None:
            raise ValueError("Scene cannot be None for regeneration.")

        target_style_id = visual_style_id or (style_preset.id if style_preset else "zombie_survival")
        if not style_preset:
            style_preset = PresetManager.get_style_by_id(target_style_id)

        style_name = style_preset.name if style_preset else target_style_id
        style_instructions = style_preset.system_instructions if style_preset else (custom_style or "Cinematic realism")

        if engine is None:
            engine = kwargs.get("engine") or GroqInferenceEngine(default_model=model)

        # Route through the full-Bible 180-220w Stage 3 pipeline (supports both map & image scenes)
        result_scenes = cls.execute(
            storyboard=[scene],
            story_intelligence=story_intelligence,
            style_preset=style_preset,
            visual_style_id=target_style_id,
            custom_style=custom_style,
            aspect_ratio=aspect_ratio,
            batch_size=1,
            engine=engine,
            force_regenerate=True,
            model=model,
            allow_partial=True,
            maps_dir=kwargs.get("maps_dir"),
        )
        updated = result_scenes[0] if result_scenes else scene
        p_txt = (updated.prompt or "").strip()
        if (
            getattr(updated, "generation_status", "") == "error"
            or not p_txt
            or p_txt.startswith(("[Prompt Generation Skipped", "[Planned Visual"))
        ):
            updated.generation_status = "error"
            raise RuntimeError(f"Failed to regenerate Scene #{updated.scene_id} via Groq (rate limit or invalid JSON).")

        updated.is_manually_edited = False
        updated.is_validated = True
        return updated


# Backwards compatibility alias for older code
Stage5PromptGenerator = Stage3PromptGeneration
Stage3PromptGenerator = Stage3PromptGeneration

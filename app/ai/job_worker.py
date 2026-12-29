"""
PySide6 QThread background workers for asynchronous job execution.
Runs entirely locally using Groq Multi-Key Engine with Qwen & Whisper acceleration.
"""
import math
import uuid
import traceback
from pathlib import Path
from typing import Optional, List, Dict, Any

try:
    from PySide6.QtCore import QThread, Signal
except (ImportError, ModuleNotFoundError):
    class QThread:
        def __init__(self, parent=None): pass
        def start(self): pass
        def isRunning(self): return False
        def terminate(self): pass
        def wait(self): pass
    class Signal:
        def __init__(self, *args): pass
        def emit(self, *args): pass
        def connect(self, *args): pass

from app.models.job import JobStatus, JobStage, ProgressInfo
from app.models.project import ProjectConfig, ImageCountMode
from app.models.presets import SubjectPreset, VisualStylePreset
from app.models.scene import VisualScene, StoryAnalysis
from app.presets.loader import PresetManager
from app.ai.schemas import (
    JobCreateRequest,
    JobStatusResponse,
    SceneRegenerateRequest,
    SceneRegenerateResponse,
)
from backend.inference.engine import GroqInferenceEngine, GeminiInferenceEngine, HybridGeminiGroqEngine
from app.ai.gemini_engine import get_gemini_engine
from backend.pipeline.stage1_story_intelligence import Stage1StoryIntelligence, Stage1Analyzer
from backend.pipeline.stage2_visual_storyboard import Stage2VisualStoryboard
from backend.pipeline.stage3_prompt_generation import Stage3PromptGeneration, Stage3PromptGenerator, Stage5PromptGenerator
from backend.pipeline.stage4_rendering import Stage4RenderingManager
from backend.pipeline.orchestrator import PipelineOrchestrator
from app.models.planning import ScheduledStoryboard, ScheduledScene, ScriptAnalysis, StoryIntelligence


class CloudJobWorker(QThread):
    """
    Background worker that executes the entire 4-stage storyboard generation locally
    powered by Groq's multi-key pooled inference engine (Qwen3-27B / GPT-OSS).
    """

    # Qt Signals matching original interface
    progress_updated = Signal(object) # ProgressInfo
    stage_changed = Signal(str)        # JobStage string
    scenes_streamed = Signal(list)     # List[VisualScene]
    analysis_ready = Signal(object)    # StoryAnalysis
    planning_ready = Signal(object, list) # (StoryAnalysis, List[VisualScene])
    prompts_ready = Signal(str, int)   # (prompts_only_path, still_prompt_count)
    job_completed = Signal(object)     # JobStatusResponse
    job_failed = Signal(str, str)      # (user_facing_error, technical_details)
    job_cancelled = Signal()

    def __init__(
        self,
        base_url: str = "",
        request: Optional[JobCreateRequest] = None,
        api_key: Optional[str] = None,
        auth_token: Optional[str] = None,
        poll_interval: float = 1.0,
        plan_only: bool = False,
        scenes_to_generate: Optional[List[VisualScene]] = None,
        analysis: Optional[StoryAnalysis] = None,
        bibles: Optional[Dict[str, Any]] = None,
        project_dir: Optional[str] = None,
        retry_failed_only: bool = False,
        parent=None
    ):
        super().__init__(parent)
        self.base_url = base_url
        self.request = request
        self.api_key = api_key
        self.auth_token = auth_token
        self.poll_interval = poll_interval
        self.plan_only = plan_only
        self.scenes_to_generate = scenes_to_generate
        self.analysis = analysis
        self.bibles = bibles
        self.project_dir = project_dir
        self.retry_failed_only = retry_failed_only
        self._is_cancelled = False
        self.job_id = f"job_{uuid.uuid4().hex[:8]}"

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        if not self.request:
            self.job_failed.emit("Invalid Request", "No generation request provided.")
            return

        try:
            raw_model = getattr(self.request, "model_name", "qwen/qwen3.8-27b") or "qwen/qwen3.8-27b"
            model_name = "qwen/qwen3.8-27b" if "qwen3-30b" in raw_model.lower() else raw_model
            engine = GroqInferenceEngine(model_name=model_name)
            gemini_pool = get_gemini_engine()
            large_engine = GeminiInferenceEngine() if gemini_pool.has_keys() else engine
            prompt_engine = HybridGeminiGroqEngine(groq_model_name=model_name) if gemini_pool.has_keys() else engine

            # Resolve Presets
            subject_preset = PresetManager.get_subject_by_id(self.request.subject_id)
            if not subject_preset:
                subject_preset = SubjectPreset(
                    id=self.request.subject_id,
                    name=self.request.subject_id,
                    description="Historical focus",
                    system_instructions=self.request.custom_subject or "Historical accuracy."
                )

            style_preset = PresetManager.get_style_by_id(self.request.visual_style_id)
            if not style_preset:
                style_preset = VisualStylePreset(
                    id=self.request.visual_style_id,
                    name=self.request.visual_style_id,
                    description="Archival style",
                    system_instructions=self.request.custom_style or "Cinematic archival photography."
                )

            config = ProjectConfig(
                subject_id=self.request.subject_id,
                custom_subject=self.request.custom_subject,
                visual_style_id=self.request.visual_style_id,
                custom_style=self.request.custom_style,
                image_count_mode=self.request.image_count_mode,
                target_image_count=self.request.target_image_count,
                timing_mode=self.request.timing_mode,
                min_duration=self.request.min_duration,
                preferred_duration=self.request.preferred_duration,
                max_duration=self.request.max_duration,
                batch_size=self.request.batch_size,
                model_name=model_name,
                animation_ratio=(
                    None
                    if getattr(self.request, "animation_ratio", None) is None
                    else float(self.request.animation_ratio)
                ),
                language=str(getattr(self.request, "language", "en") or "en"),
            )

            # -------------------------------------------------------------
            # STAGE 1: Story Intelligence & Bible Context
            # -------------------------------------------------------------
            if self._is_cancelled:
                self.job_cancelled.emit()
                return

            if self.bibles:
                story_intel = StoryIntelligence(
                    story_summary=self.bibles.get("story_bible", {}).get("logline", "") or self.request.story_text[:500],
                    characters=self.bibles.get("characters", []),
                    environments=self.bibles.get("environments", []),
                    objects_and_props=self.bibles.get("key_objects", []),
                    visual_style_bible=self.bibles.get("visual_style_bible", {})
                )
                analysis = self.analysis or story_intel.to_story_analysis()
            elif self.analysis:
                analysis = self.analysis
                story_intel = StoryIntelligence(story_summary=getattr(analysis, "story_summary", ""))
            else:
                self.stage_changed.emit("Stage 1/4: Extracting Story, Character, and Environment Bibles from script...")
                self.progress_updated.emit(ProgressInfo(
                    stage=JobStage.STORY_INTELLIGENCE,
                    status=JobStatus.RUNNING,
                    progress_percentage=10.0,
                    message="Extracting Story, Character, and Environment Bibles from script...",
                ))
                p_dir = Path(self.project_dir) if self.project_dir else None
                story_intel = Stage1StoryIntelligence.execute(
                    engine=large_engine,
                    story_text=self.request.story_text,
                    narration=self.request.narration,
                    user_visual_ideas=getattr(self.request, "user_visual_ideas", None),
                    subject_preset=subject_preset,
                    custom_subject=self.request.custom_subject,
                    style_preset=style_preset,
                    custom_style=self.request.custom_style,
                    project_dir=p_dir,
                    model=model_name,
                )
                analysis = story_intel.to_story_analysis()
                self.analysis_ready.emit(analysis)

            # -------------------------------------------------------------
            # STAGE 2: Visual Storyboard
            # -------------------------------------------------------------
            if self._is_cancelled:
                self.job_cancelled.emit()
                return

            if self.scenes_to_generate:
                planned_scenes = self.scenes_to_generate
            else:
                self.stage_changed.emit("Stage 2/4: Generating visual storyboard from script and bibles...")
                self.progress_updated.emit(ProgressInfo(
                    stage=JobStage.VISUAL_STORYBOARD,
                    status=JobStatus.RUNNING,
                    progress_percentage=30.0,
                    message="Generating visual storyboard from script and bibles...",
                ))
                planned_scenes = Stage2VisualStoryboard.execute(
                    story_intelligence=story_intel,
                    narration=self.request.narration,
                    story_text=self.request.story_text,
                    user_visual_ideas=getattr(self.request, "user_visual_ideas", None),
                    style_preset=style_preset,
                    config=config,
                    engine=large_engine,
                    animation_ratio=(
                        None
                        if getattr(config, "animation_ratio", None) is None
                        else float(config.animation_ratio)
                    ),
                    language=str(getattr(config, "language", "en") or "en"),
                    project_dir=self.project_dir,
                )

            total_scenes = len(planned_scenes)
            self.scenes_streamed.emit(planned_scenes)

            if self.plan_only:
                self.stage_changed.emit("User storyboard scenes and bible loaded. Ready for prompt expansion.")
                self.progress_updated.emit(ProgressInfo(
                    stage=JobStage.VISUAL_STORYBOARD,
                    status=JobStatus.COMPLETED,
                    progress_percentage=100.0,
                    message=f"Storyboard ready: {total_scenes} scenes ready for prompt expansion.",
                    total_scenes_target=total_scenes
                ))
                self.planning_ready.emit(analysis, planned_scenes)
                return

            # -------------------------------------------------------------
            # STAGE 3: Image Prompt Generation
            # -------------------------------------------------------------
            if self._is_cancelled:
                self.job_cancelled.emit()
                return

            batch_size = 15 if gemini_pool.has_keys() else max(1, min(config.batch_size, 15))
            engine_label = "Gemini Pool (15/batch, Groq fallback)" if gemini_pool.has_keys() else "Groq Pool"

            self.stage_changed.emit(f"Stage 3/4 [{engine_label}]: Generating prompts adhering strictly to '{style_preset.name}'...")
            self.progress_updated.emit(ProgressInfo(
                stage=JobStage.PROMPT_GENERATION,
                status=JobStatus.RUNNING,
                progress_percentage=50.0,
                message=f"Generating image prompts [{engine_label}] adhering to '{style_preset.name}'...",
                total_scenes_target=total_scenes
            ))

            def _on_prompt_batch_progress(pct: float, msg: str):
                scaled_pct = 50.0 + (pct / 100.0) * 45.0
                self.stage_changed.emit(msg)
                self.progress_updated.emit(ProgressInfo(
                    stage=JobStage.PROMPT_GENERATION,
                    status=JobStatus.RUNNING,
                    progress_percentage=scaled_pct,
                    message=msg,
                    total_scenes_target=total_scenes
                ))

            from pathlib import Path
            maps_dir = (Path(self.project_dir) / "maps") if self.project_dir else None

            def _on_stage3_checkpoint(updated_scenes):
                try:
                    self.scenes_streamed.emit(list(updated_scenes))
                except Exception:
                    pass

            def _on_prompts_ready_early(updated_scenes):
                try:
                    self.scenes_streamed.emit(list(updated_scenes))
                    if self.project_dir:
                        from app.core.exporter import StoryboardExporter
                        p_dir = Path(self.project_dir)
                        p_dir.mkdir(parents=True, exist_ok=True)
                        out_p = p_dir / "prompts_only.txt"
                        txt = StoryboardExporter.export_to_prompts_only(updated_scenes)
                        out_p.write_text(txt, encoding="utf-8")
                        cnt = sum(
                            1 for s in updated_scenes
                            if getattr(s, "needs_still_image_export", True)
                            and (getattr(s, "prompt", "") or "").strip()
                        )
                        self.prompts_ready.emit(str(out_p.resolve()), cnt)
                except Exception as exc:
                    print(f"[CloudJobWorker] prompts_ready export warning: {exc}")

            if self.retry_failed_only:
                from app.ui.widgets.prompt_grid import PromptGridWidget
                target_subset = [s for s in planned_scenes if PromptGridWidget.is_failed_or_incomplete_scene(s)]
                if target_subset:
                    updated_subset = Stage3PromptGeneration.execute(
                        storyboard=target_subset,
                        story_intelligence=story_intel,
                        style_preset=style_preset,
                        visual_style_id=self.request.visual_style_id,
                        custom_style=self.request.custom_style,
                        aspect_ratio=getattr(self.request, "aspect_ratio", "16:9"),
                        batch_size=batch_size,
                        engine=prompt_engine,
                        progress_callback=_on_prompt_batch_progress,
                        force_regenerate=True,
                        allow_partial=True,
                        maps_dir=maps_dir,
                        narration=self.request.narration,
                        batch_checkpoint_callback=lambda _s: _on_stage3_checkpoint(planned_scenes),
                    )
                    by_id = {s.scene_id: s for s in updated_subset}
                    final_scenes = [by_id.get(s.scene_id, s) for s in planned_scenes]
                else:
                    final_scenes = planned_scenes
            else:
                final_scenes = Stage3PromptGeneration.execute(
                    storyboard=planned_scenes,
                    story_intelligence=story_intel,
                    style_preset=style_preset,
                    visual_style_id=self.request.visual_style_id,
                    custom_style=self.request.custom_style,
                    aspect_ratio=getattr(self.request, "aspect_ratio", "16:9"),
                    batch_size=batch_size,
                    engine=prompt_engine,
                    progress_callback=_on_prompt_batch_progress,
                    allow_partial=True,
                    maps_dir=maps_dir,
                    narration=self.request.narration,
                    batch_checkpoint_callback=_on_stage3_checkpoint,
                    prompts_ready_callback=_on_prompts_ready_early,
                )
            self.scenes_streamed.emit(list(final_scenes))

            def _scene_failed(sc) -> bool:
                if getattr(sc, "generation_status", "") == "error":
                    return True
                if getattr(sc, "needs_still_image_export", True):
                    p_txt = (getattr(sc, "prompt", "") or "").strip()
                    if not p_txt or p_txt.startswith("[Prompt Generation Skipped") or p_txt.startswith("[Planned Visual Shot"):
                        return True
                return False

            failed_ids = [s.scene_id for s in final_scenes if _scene_failed(s)]
            error_count = len(failed_ids)
            success_count = len(final_scenes) - error_count

            if error_count > 0:
                failed_preview = ", ".join(failed_ids[:20]) + ("..." if error_count > 20 else "")
                final_status = JobStatus.PARTIAL
                final_stage = JobStage.FAILED
                final_pct = round(min(99.0, (success_count / max(1, len(final_scenes))) * 99.0), 1)
                summary_msg = (
                    f"Partial completion: {success_count}/{len(final_scenes)} scenes ready; "
                    f"{error_count} failed scene(s) need retry: {failed_preview}"
                )
            else:
                final_status = JobStatus.COMPLETED
                final_stage = JobStage.COMPLETED
                final_pct = 100.0
                summary_msg = f"Generation completed successfully! {len(final_scenes)} style-compliant scene prompts ready."

            # -------------------------------------------------------------
            # FINISHED (COMPLETED only when every scene succeeded)
            # -------------------------------------------------------------
            final_progress = ProgressInfo(
                stage=final_stage,
                status=final_status,
                progress_percentage=final_pct,
                message=summary_msg,
            )
            self.progress_updated.emit(final_progress)

            response = JobStatusResponse(
                job_id=self.job_id,
                status=final_status,
                stage=final_stage,
                progress=final_progress,
                analysis=analysis,
                scenes=final_scenes
            )
            self.job_completed.emit(response)

        except Exception as e:
            tb = traceback.format_exc()
            self.job_failed.emit("Model generation failed.", f"{str(e)}\n\n{tb}")


# Alias LocalJobWorker to CloudJobWorker for maximum compatibility
LocalJobWorker = CloudJobWorker


class SceneRegenerateWorker(QThread):
    """Background worker for regenerating a single scene without blocking UI."""

    regenerate_completed = Signal(object) # SceneRegenerateResponse
    regenerate_failed = Signal(str, str)  # (user_facing_error, technical_details)

    def __init__(
        self,
        base_url: str = "",
        request: Optional[SceneRegenerateRequest] = None,
        api_key: Optional[str] = None,
        auth_token: Optional[str] = None,
        maps_dir: Optional[str] = None,
        parent=None
    ):
        super().__init__(parent)
        self.request = request
        self.maps_dir = maps_dir

    def run(self):
        if not self.request:
            self.regenerate_failed.emit("Invalid Request", "No scene request provided.")
            return

        try:
            if self.request.scene.is_map_scene:
                from pathlib import Path
                from app.core.map_engine import MapEngine

                target_maps_dir = Path(self.maps_dir) if self.maps_dir else Path("projects/maps_cache")
                sc_copy = self.request.scene.model_copy(deep=True)
                mp4_path = MapEngine.render_scene_map(sc_copy, target_maps_dir, force=True)
                eng = (sc_copy.map_spec or {}).get("engine", "mapcast").upper()
                sc_copy.prompt = f"[MAP ANIMATION - {eng}] {sc_copy.visual_subject}"
                sc_copy.map_video_path = mp4_path
                sc_copy.generation_status = "generated"
                sc_copy.is_validated = True
                resp = SceneRegenerateResponse(
                    scene_id=sc_copy.scene_id,
                    prompt=sc_copy.prompt,
                    scene=sc_copy,
                )
                self.regenerate_completed.emit(resp)
                return

            if self.request.scene.is_stickadox_scene:
                from pathlib import Path
                from app.core.stickadox_engine import StickadoxEngine
                from app.core.map_engine import MapEngine

                base_dir = Path(self.maps_dir).parent if self.maps_dir else Path("projects/_cache")
                target_stick_dir = base_dir / "stickadox"
                sc_copy = self.request.scene.model_copy(deep=True)
                w, h = MapEngine.dimensions_for_aspect(getattr(self.request, "aspect_ratio", "16:9"))
                raw_model = getattr(self.request, "model_name", "qwen/qwen3.8-27b") or "qwen/qwen3.8-27b"
                engine = GroqInferenceEngine(model_name=raw_model)
                sc_copy.stickadox_spec = StickadoxEngine.direct_scene_with_llm(
                    sc_copy,
                    story_context=self.request.story_summary or "",
                    style_id=self.request.visual_style_id,
                    engine=engine,
                    width=w,
                    height=h,
                )
                StickadoxEngine.render_all_stickadox_scenes(
                    [sc_copy],
                    target_stick_dir,
                    width=w,
                    height=h,
                    style_id=self.request.visual_style_id,
                    force=True,
                )
                tpl = (sc_copy.stickadox_spec or {}).get("template", "Stickadox")
                sc_copy.prompt = f"[STICKADOX ANIMATION - {tpl}] {sc_copy.visual_subject}"
                sc_copy.generation_status = "generated"
                sc_copy.is_validated = True
                resp = SceneRegenerateResponse(
                    scene_id=sc_copy.scene_id,
                    prompt=sc_copy.prompt,
                    scene=sc_copy,
                )
                self.regenerate_completed.emit(resp)
                return

            if self.request.scene.is_motion_scene:
                from pathlib import Path
                from app.core.motion_engine import MotionGraphicsEngine
                from app.core.map_engine import MapEngine

                base_dir = Path(self.maps_dir).parent if self.maps_dir else Path("projects/_cache")
                target_motion_dir = base_dir / "motion"
                sc_copy = self.request.scene.model_copy(deep=True)
                w, h = MapEngine.dimensions_for_aspect(getattr(self.request, "aspect_ratio", "16:9"))
                MotionGraphicsEngine.render_all_motion_scenes([sc_copy], target_motion_dir, width=w, height=h, force=True)
                sc_copy.generation_status = "generated"
                sc_copy.is_validated = True
                resp = SceneRegenerateResponse(
                    scene_id=sc_copy.scene_id,
                    prompt=sc_copy.prompt,
                    scene=sc_copy,
                )
                self.regenerate_completed.emit(resp)
                return
            raw_model = getattr(self.request, "model_name", "qwen/qwen3.8-27b") or "qwen/qwen3.8-27b"
            model_name = "qwen/qwen3.8-27b" if "qwen3-30b" in raw_model.lower() else raw_model
            engine = GroqInferenceEngine(model_name=model_name)
            gemini_pool = get_gemini_engine()
            large_engine = GeminiInferenceEngine() if gemini_pool.has_keys() else engine
            prompt_engine = HybridGeminiGroqEngine(groq_model_name=model_name) if gemini_pool.has_keys() else engine

            subject_preset = PresetManager.get_subject_by_id(self.request.subject_id)
            if not subject_preset:
                subject_preset = SubjectPreset(
                    id=self.request.subject_id,
                    name=self.request.subject_id,
                    description="Subject",
                    system_instructions=self.request.custom_subject or ""
                )

            style_preset = PresetManager.get_style_by_id(self.request.visual_style_id)
            if not style_preset:
                style_preset = VisualStylePreset(
                    id=self.request.visual_style_id,
                    name=self.request.visual_style_id,
                    description="Visual Style",
                    system_instructions=self.request.custom_style or ""
                )

            from backend.pipeline.stage1_story_intelligence import StoryIntelligence
            story_intel = None
            if getattr(self.request, "bibles", None):
                b = self.request.bibles
                story_intel = StoryIntelligence(
                    story_summary=b.get("story_summary", self.request.story_summary or ""),
                    characters=b.get("characters", []),
                    environments=b.get("environments", []),
                    objects_and_props=b.get("objects_and_props", []),
                    visual_style_bible=b.get("visual_style_bible", {}),
                )

            regenerated = Stage3PromptGenerator.regenerate_single_scene(
                engine=engine,
                scene=self.request.scene,
                story_intelligence=story_intel,
                story_summary=self.request.story_summary or "",
                subject_preset=subject_preset,
                style_preset=style_preset,
                custom_subject=self.request.custom_subject,
                custom_style=self.request.custom_style,
                aspect_ratio=getattr(self.request, "aspect_ratio", "16:9"),
                continuity=self.request.continuity,
                model=model_name,
                maps_dir=self.maps_dir,
            )

            resp = SceneRegenerateResponse(
                scene_id=regenerated.scene_id,
                visual_subject=regenerated.visual_subject,
                prompt=regenerated.prompt,
                framing_suggestion=regenerated.framing_suggestion,
                scene=regenerated,
                is_valid=True
            )
            self.regenerate_completed.emit(resp)
        except Exception as e:
            tb = traceback.format_exc()
            self.regenerate_failed.emit("Scene regeneration failed.", f"{str(e)}\n\n{tb}")

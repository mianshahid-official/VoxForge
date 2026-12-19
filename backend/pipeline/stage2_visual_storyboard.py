"""
Stage 2: Visual Storyboard Module for PromptBeast.
Converts narration and visual ideas into an optimized structured storyboard
with precise timestamps, concrete visual descriptions, camera framing, and bible references.
Does NOT generate image prompts at this stage.
"""
import json
import math
import re
from pathlib import Path
from typing import List, Optional, Dict, Any, Callable

from app.models.scene import VisualScene
from app.models.planning import StoryIntelligence, ScriptAnalysis
from app.models.timeline import NarrationData
from app.models.presets import VisualStylePreset
from app.models.project import ProjectConfig
from app.core.narration_workflow import parse_visual_breakdown_text, align_visuals_with_timestamps
from backend.inference.engine import BaseInferenceEngine


class Stage2VisualStoryboard:
    """
    Stage 2: Builds an optimized visual storyboard matching visuals to narration timing,
    preserving character and environment continuity without generating image prompts.
    """

    @classmethod
    def execute(
        cls,
        story_intelligence: StoryIntelligence,
        narration: Optional[NarrationData] = None,
        story_text: str = "",
        user_visual_ideas: Optional[str] = None,
        style_preset: Optional[VisualStylePreset] = None,
        config: Optional[ProjectConfig] = None,
        engine: Optional[BaseInferenceEngine] = None,
        min_duration: float = 2.0,
        max_duration: float = 6.0,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
        animation_ratio: Optional[float] = None,
        language: str = "en",
        director_plan: Optional[Any] = None,
        project_dir: Optional[Any] = None,
        force_regenerate_plan: bool = False,
    ) -> List[VisualScene]:
        """
        Builds the complete structured visual storyboard.
        """
        # Determine duration limits from config if available
        if config:
            min_dur = getattr(config, "min_duration", min_duration) or min_duration
            max_dur = getattr(config, "max_duration", max_duration) or max_duration
            if animation_ratio is None:
                cfg_ratio = getattr(config, "animation_ratio", None)
                animation_ratio = None if cfg_ratio is None else float(cfg_ratio)
            if not language or language == "en":
                language = str(getattr(config, "language", "en") or "en")
        else:
            min_dur = min_duration
            max_dur = max_duration

        scenes: List[VisualScene] = []

        # Case A: User supplied visual breakdown ideas (e.g. sample data.txt)
        if user_visual_ideas and user_visual_ideas.strip():
            items = parse_visual_breakdown_text(user_visual_ideas.strip())
            if items:
                print(
                    f"[DIRECTOR BYPASS] Executing user-supplied storyboard breakdown "
                    f"({len(items)} items); Director generation skipped.",
                    flush=True,
                )
                scenes = align_visuals_with_timestamps(
                    visual_items=items,
                    narration=narration,
                    total_audio_duration=narration.duration_seconds if narration else None
                )

        # Case B: Execute pre-built or existing validated director_plan.json (primary path)
        used_director = False
        active_sid = getattr(style_preset, "id", "") if style_preset else ""
        if not scenes and director_plan is not None:
            from backend.pipeline.visual_director import VisualDirector
            scenes = VisualDirector.plan_to_scenes(director_plan)
            used_director = True

        if not scenes and project_dir is not None and not force_regenerate_plan:
            from backend.pipeline.visual_director import VisualDirector
            existing_plan, reasons = VisualDirector.load_validated_plan(
                project_dir=Path(project_dir),
                narration=narration,
                script_text=story_text,
                style_id=active_sid,
                animation_ratio=animation_ratio,
            )
            if existing_plan is not None:
                print(
                    f"[DIRECTOR] Loaded and validated existing director_plan.json "
                    f"({existing_plan.total_visuals} visuals); skipping regeneration.",
                    flush=True,
                )
                scenes = VisualDirector.plan_to_scenes(existing_plan)
                used_director = True
            elif reasons and reasons[0] != "director_plan.json not found":
                print(
                    "[DIRECTOR] Existing director_plan.json invalid — regenerating. Reason(s):\n"
                    + "\n".join(f"  - {r}" for r in reasons[:10]),
                    flush=True,
                )

        if not scenes and engine is not None:
            from backend.pipeline.visual_director import VisualDirector
            # None = style quota default; 0.0 = strictly 0% animated
            plan = VisualDirector.create_plan(
                script_text=story_text,
                narration=narration,
                story_intelligence=story_intelligence,
                style_id=active_sid,
                engine=engine,
                animation_ratio=animation_ratio,
                language=language,
                project_dir=project_dir,
                progress_callback=progress_callback,
            )
            scenes = VisualDirector.plan_to_scenes(plan)
            used_director = True

        # Case C: Offline deterministic fallback (only when no LLM engine and no user breakdown)
        if not scenes:
            scenes = cls._plan_scenes_from_narration(
                story_intelligence=story_intelligence,
                narration=narration,
                story_text=story_text,
                min_dur=min_dur,
                max_dur=max_dur
            )

        # Enhance scenes with bible references, characters, environments, and visual descriptions
        cls._enrich_scenes_with_intelligence(scenes, story_intelligence)

        # When executed from VisualDirector, preserve exact validated plan without regex forcing or blind hook relabeling
        if used_director:
            return scenes

        # Seamless timeline: heal natural sentence pauses (gaps <= 2.0s) between scenes
        for i in range(len(scenes) - 1):
            curr_s = scenes[i]
            next_s = scenes[i + 1]
            gap = float(next_s.start) - float(curr_s.end)
            if 0.0 < gap <= 2.0:
                curr_s.end = round(float(next_s.start), 2)
                curr_s.duration = round(float(curr_s.end) - float(curr_s.start), 2)

        return scenes

    @classmethod
    def _plan_scenes_from_narration(
        cls,
        story_intelligence: StoryIntelligence,
        narration: Optional[NarrationData],
        story_text: str,
        min_dur: float,
        max_dur: float
    ) -> List[VisualScene]:
        scenes: List[VisualScene] = []

        if narration and narration.words:
            # Group words into 2.0s - 4.0s visual pacing chunks
            words = narration.words
            chunk_words = []
            chunk_start = words[0].start
            w_start_idx = 0

            for idx, w in enumerate(words):
                chunk_words.append(w.word)
                curr_dur = w.end - chunk_start
                is_sentence_end = w.word.rstrip().endswith((".", "!", "?"))
                is_clause_end = w.word.rstrip().endswith((",", ";", ":"))
                is_last_word = (idx == len(words) - 1)

                should_split = False
                if curr_dur >= max_dur:
                    should_split = True
                elif curr_dur >= min_dur and (is_sentence_end or is_clause_end):
                    should_split = True
                elif is_last_word:
                    should_split = True

                if should_split and chunk_words:
                    s_id = f"{len(scenes) + 1:03d}"
                    seg_text = " ".join(chunk_words).strip()
                    end_time = w.end
                    dur = max(0.5, round(end_time - chunk_start, 2))

                    scenes.append(VisualScene(
                        scene_id=s_id,
                        index=len(scenes) + 1,
                        start=round(chunk_start, 2),
                        end=round(end_time, 2),
                        duration=dur,
                        start_word_index=w_start_idx,
                        end_word_index=idx,
                        narration_excerpt=seg_text,
                        visual_subject=f"Visual scene: {seg_text[:70]}",
                        visual_idea=f"Depicts: {seg_text}",
                        visual_description=f"Action and environment illustrating {seg_text}",
                        prompt="",
                        generation_status="pending"
                    ))

                    # Reset for next chunk
                    chunk_words = []
                    w_start_idx = idx + 1
                    if idx + 1 < len(words):
                        chunk_start = words[idx + 1].start
        else:
            # Script-only mode: slice sentences on clause boundaries and 6-9 word beats (2.0s - 4.0s)
            text = story_text or story_intelligence.story_summary
            raw_clauses = [c.strip() for c in re.split(r"(?<=[.!?,;:\u2014])\s+", text) if c.strip()]
            if not raw_clauses:
                raw_clauses = [text] if text else ["Opening establishing shot."]

            # Target 5-10 words (2-4s) on clause boundaries, flexible up to 14 words (~5.6s) to keep phrases intact
            chunks: List[str] = []
            buf: List[str] = []
            for clause in raw_clauses:
                c_words = clause.split()
                if len(c_words) > 14:
                    if buf:
                        chunks.append(" ".join(buf))
                        buf = []
                    for j in range(0, len(c_words), 10):
                        sub = c_words[j:j + 10]
                        if len(sub) < 4 and chunks:
                            chunks[-1] = chunks[-1] + " " + " ".join(sub)
                        else:
                            chunks.append(" ".join(sub))
                else:
                    if buf and len(buf) + len(c_words) <= 10:
                        buf.extend(c_words)
                    else:
                        if buf:
                            chunks.append(" ".join(buf))
                        buf = list(c_words)
            if buf:
                if len(buf) < 4 and chunks:
                    chunks[-1] = chunks[-1] + " " + " ".join(buf)
                else:
                    chunks.append(" ".join(buf))

            curr_t = 0.0
            words_per_sec = 2.5
            for i, chunk_text in enumerate(chunks):
                s_id = f"{i + 1:03d}"
                est_dur = round(max(min_dur, min(max_dur, len(chunk_text.split()) / words_per_sec)), 2)
                start_t = curr_t
                end_t = curr_t + est_dur
                curr_t = end_t
                scenes.append(VisualScene(
                    scene_id=s_id,
                    index=i + 1,
                    start=round(start_t, 2),
                    end=round(end_t, 2),
                    duration=est_dur,
                    narration_excerpt=chunk_text,
                    visual_subject=f"Visual scene: {chunk_text[:70]}",
                    visual_idea=f"Depicts: {chunk_text}",
                    visual_description=f"Action and environment illustrating {chunk_text}",
                    prompt="",
                    generation_status="pending"
                ))

        # Seamless timeline: heal natural sentence pauses (gaps <= 2.0s) between scenes
        for i in range(len(scenes) - 1):
            curr_s = scenes[i]
            next_s = scenes[i + 1]
            gap = float(next_s.start) - float(curr_s.end)
            if 0.0 < gap <= 2.0:
                curr_s.end = round(float(next_s.start), 2)
                curr_s.duration = round(float(curr_s.end) - float(curr_s.start), 2)

        return scenes

    @classmethod
    def _enrich_scenes_with_intelligence(
        cls,
        scenes: List[VisualScene],
        story_intelligence: StoryIntelligence
    ):
        """
        Attaches character tags, environment IDs, and camera framing suggestions
        from StoryIntelligence to each scene based on narrative matching.
        """
        chars = story_intelligence.characters or []
        envs = story_intelligence.environments or []

        for idx, scene in enumerate(scenes):
            combined_text = f"{scene.narration_excerpt} {scene.visual_idea} {scene.visual_subject} {scene.visual_description}".lower()

            # Detect characters (preserve LLM-assigned characters if present)
            if not scene.character_ids:
                found_chars = []
                for c in chars:
                    c_name = str(c.get("name", "")).strip()
                    if c_name and c_name.lower() in combined_text:
                        found_chars.append(c_name)
                scene.character_ids = found_chars

            # Detect primary location (never force envs[0] onto unrelated scenes!)
            if not scene.environment or scene.environment == "Story environment":
                found_env = None
                for e in envs:
                    e_name = str(e.get("name", "")).strip()
                    if e_name and e_name.lower() in combined_text:
                        found_env = e_name
                        break
                scene.location_id = found_env or scene.location_id
                scene.environment = found_env or ""
            elif not scene.location_id:
                scene.location_id = scene.environment

            # Enrich visual description and composition
            if not scene.visual_description:
                scene.visual_description = scene.visual_idea or f"Visual depiction of: {scene.narration_excerpt[:80]}"

            if not scene.composition:
                # Alternate dynamic camera compositions
                shot_rotations = [
                    "Wide cinematic establishing shot, eye-level framing",
                    "Medium shot capturing physical action and immediate surroundings",
                    "Close-up focal shot emphasizing tension, expression, or key prop",
                    "Low-angle dramatic perspective emphasizing scale and atmosphere",
                    "Over-the-shoulder perspective framing subject against environment"
                ]
                scene.composition = shot_rotations[idx % len(shot_rotations)]

"""
Data models for the Visual Director Stage (`director_plan.json`).

Single source of truth consumed by Stage 2, Stage 3, UI preview, VideoRenderer,
and Modal cloud rendering.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


ANIMATED_MODALITIES = (
    "tactical_map",
    "stickadox_scene",
    "historical_document",
    "data_counter",
    "infographic_chart",
)

ALL_DIRECTOR_MODALITIES = ("cinematic_scene",) + ANIMATED_MODALITIES


class ContinuityState(BaseModel):
    who: List[str] = Field(default_factory=list)
    where: str = Field(default="")
    when: str = Field(default="")


class HookDesign(BaseModel):
    visual_id: str = Field(default="001")
    strategy: str = Field(default="")
    rationale: str = Field(default="")


class NarratorCue(BaseModel):
    show: bool = Field(default=False)
    side: str = Field(default="right", description="'left' or 'right'")
    pose: str = Field(default="idle", description="'idle', 'point', 'wave', 'present'")
    role: str = Field(default="", description="e.g. 'presenting framed still', 'pointing at map feature'")


class DirectorVisual(BaseModel):
    visual_id: str = Field(..., description="Zero-padded unique visual id, e.g. '001'")
    start_word_idx: int = Field(..., ge=0)
    end_word_idx: int = Field(..., ge=0)
    start_time: float = Field(..., ge=0.0)
    end_time: float = Field(..., ge=0.0)
    duration: float = Field(..., gt=0.0)
    narration_text: str = Field(default="")
    modality: str = Field(default="cinematic_scene")
    modality_rationale: str = Field(default="")
    framing: str = Field(default="medium")
    camera_motion: str = Field(default="static")
    transition_in: str = Field(default="cut")
    overlay_intent: str = Field(default="")
    content_brief: str = Field(default="")
    continuity_state: ContinuityState = Field(default_factory=ContinuityState)
    setup_id: str = Field(default="", description="Globally unique visual setup identifier (never reused)")
    is_hook: bool = Field(default=False)
    narrator_cue: Optional[NarratorCue] = None
    show_subtitles: bool = Field(default=True)
    map_focus: List[str] = Field(default_factory=list)
    era_year: Optional[int] = None
    route_endpoints: List[str] = Field(default_factory=list)
    card_data: Optional[Dict[str, Any]] = None


class DirectorPlan(BaseModel):
    version: int = Field(default=1)
    style_id: str = Field(default="century_old_photograph")
    animation_ratio: float = Field(default=0.4, ge=0.0, le=1.0)
    language: str = Field(default="en")
    total_visuals: int = Field(default=0)
    total_words: int = Field(default=0)
    total_duration: float = Field(default=0.0)
    modality_counts: Dict[str, int] = Field(default_factory=dict)
    target_modality_counts: Dict[str, int] = Field(default_factory=dict)
    target_animated_count: int = Field(default=0)
    target_still_count: int = Field(default=0)
    hook_design: Optional[HookDesign] = None
    visuals: List[DirectorVisual] = Field(default_factory=list)
    validation_passed: bool = Field(default=False)
    validation_errors: List[str] = Field(default_factory=list)
    repair_rounds_used: int = Field(default=0)

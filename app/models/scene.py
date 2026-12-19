"""
Data models for visual scenes, storyboard units, and continuity specifications.
"""
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, model_validator


class CharacterContinuity(BaseModel):
    name: str
    role: Optional[str] = None
    physical_description: str
    clothing: Optional[str] = None
    key_features: Optional[str] = None


class LocationContinuity(BaseModel):
    name: str
    architectural_style: Optional[str] = None
    environmental_features: str
    lighting_mood: Optional[str] = None


class ObjectContinuity(BaseModel):
    name: str
    visual_description: str
    significance: Optional[str] = None


class TimePeriodContinuity(BaseModel):
    era: str = Field(default="Historical Century-Old Era", description="Specific historical era or epoch")
    decade_or_year: Optional[str] = Field(default=None, description="Estimated year or decade")
    technology_level: str = Field(default="", description="Available technology, transport, machinery, communication")
    lighting_methods: str = Field(default="", description="Authentic historical lighting sources (gaslamps, oil lanterns, candles, sunlight)")
    wardrobe_norms: str = Field(default="", description="Period-accurate fabrics, hats, collars, workwear conventions")
    atmosphere_notes: str = Field(default="", description="Sensory and atmospheric period details")

    @property
    def is_photographic_era(self) -> bool:
        """Returns True only if the historical setting is within the photographic age (circa 1845 onward)."""
        import re
        text = f"{self.era} {self.decade_or_year or ''}".lower()
        years = [int(y) for y in re.findall(r"\b(1\d{3}|20\d{2})\b", text)]
        if years:
            return any(y >= 1845 for y in years)
        pre_photo = ["ancient", "rome", "roman", "greece", "greek", "medieval", "middle ages", "1453", "crusade", "byzantine", "renaissance", "napoleonic", "1700", "1600", "1500", "1400", "bc", "b.c.", "antiquity"]
        if any(k in text for k in pre_photo):
            return False
        photo_keywords = ["victorian", "edwardian", "civil war", "industrial", "185", "186", "187", "188", "189", "190", "191", "192", "ww1", "ww2", "world war"]
        return any(k in text for k in photo_keywords)


class StoryContinuity(BaseModel):
    character_continuity_needed: bool = True
    characters: List[CharacterContinuity] = Field(default_factory=list)
    location_continuity_needed: bool = True
    locations: List[LocationContinuity] = Field(default_factory=list)
    object_continuity_needed: bool = True
    key_objects: List[ObjectContinuity] = Field(default_factory=list)
    time_period: Optional[TimePeriodContinuity] = None


class DirectorActor(BaseModel):
    name: str = Field(default="")
    preset: str = Field(default="narrator_male")
    pose: str = Field(default="idle")
    expression: str = Field(default="neutral")
    position: str = Field(default="center")
    role: str = Field(default="")


class DirectorShot(BaseModel):
    shot_type: str = Field(
        default="cinematic_scene",
        description="cinematic_scene | framed_archival | stickadox_stage | tactical_map | parchment_card",
    )
    visual_match_reason: str = Field(default="")
    composition: str = Field(default="")
    environment: str = Field(default="")
    actors: List[DirectorActor] = Field(default_factory=list)
    props: List[str] = Field(default_factory=list)
    labels: List[str] = Field(default_factory=list)
    map_focus: Dict[str, Any] = Field(default_factory=dict)
    frame_caption: str = Field(default="")
    frame_subtitle: str = Field(default="")
    frame_layout: str = Field(default="single", description="single | single_with_bullets | dual_comparison")
    bullets: List[str] = Field(default_factory=list, description="2-3 short trait bullets beside framed portrait")
    lighting_mood: str = Field(default="bright_gallery", description="bright_gallery | warm_interior | dark_candlelight")
    secondary_image_path: Optional[str] = Field(default=None, description="Optional second image for dual_comparison")
    narrator_cue: Dict[str, Any] = Field(default_factory=lambda: {"show": False, "side": "left"})


class VisualScene(BaseModel):
    scene_id: str = Field(..., description="Unique formatted scene identifier, e.g. '001'")
    start: float = Field(..., ge=0.0, description="Start timestamp in seconds")
    end: float = Field(..., ge=0.0, description="End timestamp in seconds")
    duration: float = Field(..., ge=0.0, description="Duration in seconds")
    start_word_index: Optional[int] = Field(default=None, description="Index of first spoken word in narration array")
    end_word_index: Optional[int] = Field(default=None, description="Index of last spoken word in narration array")
    start_word: Optional[str] = Field(default=None, description="First spoken word")
    end_word: Optional[str] = Field(default=None, description="Last spoken word")
    narration_excerpt: str = Field(default="", description="Spoken narration text corresponding to this scene")
    visual_subject: str = Field(..., description="Concrete visual subject of the scene")
    action: str = Field(default="", description="Specific physical event or action taking place in frame")
    environment: str = Field(default="", description="Specific physical environment, architecture, terrain")
    composition: str = Field(default="", description="Composition framing, camera angle, and focal point")
    emotional_tone: str = Field(default="", description="Dramatic mood or emotional beat")
    historical_confidence: str = Field(default="well_supported_reconstruction", description="documented | well_supported_reconstruction | artistic_interpretation | uncertain")
    historical_event: Optional[str] = Field(default="", description="The specific historical event from story decomposition this scene depicts")
    transition_to_next_scene: Optional[str] = Field(default="", description="Visual or causal transition to next scene")
    visual_modality: str = Field(default="cinematic_scene", description="Visual type: cinematic_scene, infographic_chart, blueprint_schematic, historical_document, tactical_map, data_counter")
    modality_rationale: str = Field(default="", description="Director rationale linking modality to spoken narration")
    camera_motion: Optional[str] = Field(default=None, description="Per-scene camera motion: static, zoom_in, zoom_out, pan_left_right, pan_right_left")
    transition_in: str = Field(default="cut", description="Per-scene transition in: cut, dip_black, crossfade, flash_cut")
    narrator_cue: Optional[Dict[str, Any]] = Field(default=None, description="Per-scene narrator cue: {show, side, pose, role}")
    show_subtitles: bool = Field(default=True, description="Whether subtitles render on this visual")
    map_focus: List[str] = Field(default_factory=list, description="Explicit place names allowed on historical maps for this scene")
    era_year: Optional[int] = Field(default=None, description="Historical year for period-filtered map labels")
    route_endpoints: List[str] = Field(default_factory=list, description="Explicit from/to place names for map routes")
    card_data: Optional[Dict[str, Any]] = Field(default=None, description="Structured numeric data for code-computed card arithmetic")
    overlay_intent: str = Field(default="", description="Director intent for on-screen overlay callout/stat/quote")
    setup_id: str = Field(default="", description="Globally unique visual setup ID from director_plan.json")
    director_plan_visual_id: Optional[str] = Field(default=None, description="Linked visual_id in director_plan.json")
    is_hook: bool = Field(default=False, description="True if designated as opening hook visual")
    visual_purpose: Optional[str] = Field(default="", description="Why this visual accompanies this narration moment")
    framing_suggestion: Optional[str] = Field(default="", description="Recommended camera framing and angle")
    prompt: str = Field(default="", description="Full generated image generation prompt")
    image_path: Optional[str] = Field(default=None, description="Absolute path to generated image file on disk")
    map_spec: Optional[Dict[str, Any]] = Field(default=None, description="Structured map animation spec for tactical_map scenes")
    map_video_path: Optional[str] = Field(default=None, description="Absolute path to rendered map animation .mp4 on disk")
    motion_spec: Optional[Dict[str, Any]] = Field(default=None, description="Structured motion graphic spec for document/counter/chart scenes")
    motion_video_path: Optional[str] = Field(default=None, description="Absolute path to rendered motion graphic .mp4 on disk")
    stickadox_spec: Optional[Dict[str, Any]] = Field(default=None, description="Structured Stickadox vector animation spec")
    stickadox_video_path: Optional[str] = Field(default=None, description="Absolute path to rendered Stickadox animation .mp4 on disk")
    overlay_specs: List[Dict[str, Any]] = Field(default_factory=list, description="Layered alpha-overlay specs composited over base image or map")
    overlay_video_path: Optional[str] = Field(default=None, description="Absolute path to rendered transparent overlay .webm/.mov on disk")
    director_shot: Optional[DirectorShot] = Field(default=None, description="Pre-Stage 3 DocumentaryDirector shot blueprint")
    continuity_tags: List[str] = Field(default_factory=list, description="Referenced recurring character/location/object tags")
    source_narrative_beat_ids: List[str] = Field(default_factory=list, description="IDs of source narrative beats")
    source_visual_beat_ids: List[str] = Field(default_factory=list, description="IDs of source visual beats")
    character_ids: List[str] = Field(default_factory=list, description="Character IDs appearing in this scene")
    location_id: Optional[str] = Field(default=None, description="Primary location ID")
    chronological_order: Optional[int] = Field(default=None, description="Chronological sequence position")
    index: Optional[int] = Field(default=None, description="1-based scene index")
    is_manually_edited: bool = Field(default=False, description="Whether the prompt or timing was manually modified by user")
    is_approved: bool = Field(default=False, description="Whether this scene prompt is approved by user and protected from regeneration")
    is_validated: bool = Field(default=False, description="Whether this scene has passed timeline and prompt quality checks")
    validation_notes: Optional[str] = Field(default=None, description="Validation feedback or warnings")
    visual_idea: str = Field(default="", description="User-supplied or planned visual idea")
    visual_description: str = Field(default="", description="Concrete visual description of shot")
    image_requirements: str = Field(default="", description="Specific requirements for prompt generation")
    generation_status: str = Field(default="pending", description="pending | generating | generated | error")

    @property
    def visual_summary(self) -> str:
        return self.visual_subject

    @property
    def is_map_scene(self) -> bool:
        return self.visual_modality == "tactical_map" or bool(self.map_spec) or bool(self.map_video_path)

    @property
    def is_motion_scene(self) -> bool:
        return (
            self.visual_modality in ("historical_document", "data_counter", "infographic_chart")
            or bool(self.motion_spec)
            or bool(self.motion_video_path)
        )

    @property
    def is_stickadox_scene(self) -> bool:
        return self.visual_modality == "stickadox_scene" or bool(self.stickadox_spec) or bool(self.stickadox_video_path)

    @property
    def is_framed_archival(self) -> bool:
        return (
            self.visual_modality == "framed_archival"
            or (self.director_shot is not None and self.director_shot.shot_type == "framed_archival")
        )

    @property
    def needs_image_prompt(self) -> bool:
        return not self.is_map_scene and not self.is_stickadox_scene and not self.is_motion_scene

    @property
    def needs_still_image_export(self) -> bool:
        """True only for scenes that actually consume a user-generated still image (excludes map/stickadox/motion)."""
        return not self.is_map_scene and not self.is_stickadox_scene and not self.is_motion_scene and not self.rendered_video_path

    @property
    def rendered_video_path(self) -> Optional[str]:
        return self.map_video_path or self.stickadox_video_path or self.motion_video_path

    @model_validator(mode="after")
    def compute_and_verify_duration(self):
        calculated = round(self.end - self.start, 3)
        if calculated < 0:
            raise ValueError(f"Scene {self.scene_id} end time ({self.end}) cannot precede start time ({self.start})")
        # Ensure duration is synced
        if abs(self.duration - calculated) > 0.05:
            self.duration = calculated
        return self


class StoryAnalysis(BaseModel):
    story_summary: str = Field(default="", description="High-level narrative summary")
    major_historical_events: List[str] = Field(default_factory=list, description="Ordered chronological sequence of major historical events")
    cause_and_effect_flow: List[str] = Field(default_factory=list, description="Causal progression linking events across the narrative arc")
    historical_uncertainties: List[str] = Field(default_factory=list, description="Historically contested or undocumented moments that require artistic reconstruction")
    narrative_beats: List[dict] = Field(default_factory=list)
    facts_and_claims: List[dict] = Field(default_factory=list)
    continuity: StoryContinuity = Field(default_factory=StoryContinuity)
    visual_tone_notes: Optional[str] = Field(default="")
    thumbnail_headline: Optional[str] = Field(default="", description="High-CTR 2-4 word uppercase headline for thumbnail")
    thumbnail_prompt: Optional[str] = Field(default="", description="Dedicated high-CTR visual composition prompt for thumbnail")

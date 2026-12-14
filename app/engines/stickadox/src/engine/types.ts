export type EaseType = 'linear' | 'easeOut' | 'easeIn' | 'easeInOut' | 'backOut';

export interface KeyframeTrack {
  targetId: string;
  prop: 'x' | 'y' | 'scale' | 'rotation' | 'opacity';
  from: number;
  to: number;
  startOffset: number;
  endOffset: number;
  ease?: EaseType;
}

export type CharacterPreset =
  | 'protagonist_orange'
  | 'soldier_olive'
  | 'tommy_khaki'
  | 'engineer_blue'
  | 'scientist_bun'
  | 'tech_yellow_cap'
  | 'guard_white_cap'
  | 'woman_yellow'
  | 'alien_cyan'
  | 'office_coworker'
  | 'teacher_glasses'
  | 'student_casual'
  | 'executive_suit'
  | 'partner_purple'
  | 'scholar_historian';

export type CharacterPose =
  | 'idle'
  | 'walk'
  | 'run'
  | 'swim'
  | 'float_back'
  | 'crawl'
  | 'point'
  | 'wave'
  | 'sit'
  | 'panic';

export type CharacterExpression =
  | 'neutral'
  | 'happy'
  | 'shocked'
  | 'terrified'
  | 'sad'
  | 'angry'
  | 'alien';

export type MouthMode =
  | 'closed'
  | 'smile'
  | 'frown'
  | 'o_gasp'
  | 'squiggle'
  | 'talk_cadence';

export interface CharacterPlacement {
  id: string;
  preset: CharacterPreset;
  x: number;
  y: number;
  scale: number;
  facing: 'left' | 'right';
  pose: CharacterPose;
  expression: CharacterExpression;
  mouthMode: MouthMode;
  rimColor: string;
  rimSide: 'left' | 'right';
  sweat?: boolean;
  tears?: boolean;
  lifeRing?: boolean;
  headTilt?: number;
}

export type ShotTemplate =
  | 'TitleHook'
  | 'EcuReaction'
  | 'SideStage'
  | 'WideEstablishing'
  | 'BlueprintHud'
  | 'PovInsert'
  | 'SplitDilemma'
  | 'OutroCard'
  | 'CaseFileDossier'
  | 'VerdictCards';

export type EnvironmentPreset =
  | 'space_stars'
  | 'mars_surface'
  | 'mars_cavern'
  | 'ocean_night'
  | 'underwater_rays'
  | 'city_night'
  | 'war_beach'
  | 'control_room'
  | 'blueprint_grid'
  | 'sunset_cemetery'
  | 'elevator'
  | 'classroom'
  | 'boardroom'
  | 'living_room_dark'
  | 'cafe_abandoned'
  | 'home_table'
  | 'office_desk';

export type ParticleMode = 'none' | 'stars' | 'dust' | 'bubbles' | 'rain';

export type HudWidgetType =
  | 'StatBar'
  | 'TrajectoryMap'
  | 'DnaHelix'
  | 'TargetReticle'
  | 'CasualtyGrid'
  | 'SonarRadar'
  | 'WaveformSpike'
  | 'SecretLocks'
  | 'CognitiveOverload';

export type PovWidgetType =
  | 'WristWatch'
  | 'PhotoHold'
  | 'RifleShake'
  | 'CctvGrid'
  | 'TwoButtons3D'
  | 'MicroscopeSlide';

export interface SplitConfig {
  topSceneId: string;
  bottomSceneId: string;
  topLabel?: string;
  bottomLabel?: string;
  showEcg?: boolean;
  digitalTimerStart?: number;
}

export interface SceneSpec {
  id: string;
  start: number;
  end: number;
  template: ShotTemplate;
  environment: EnvironmentPreset;
  particleMode: ParticleMode;
  timeBadge?: string;
  calloutText?: { text: string; color: string; y: number };
  characters?: CharacterPlacement[];
  ripplesAt?: number[];
  shakeAt?: number[];
  hudConfig?: Record<string, unknown>;
  povConfig?: Record<string, unknown>;
  splitConfig?: SplitConfig;
  countdownValue?: number;
  countdownTimeline?: Array<{ offset: number; value: number }>;
  tracks?: KeyframeTrack[];
  wordTimings?: Array<{ word: string; start: number; end: number }>;
  transparent?: boolean;
  archiveGrade?: boolean;
}

export type SfxPreset = 'boom' | 'splash' | 'ring_ping' | 'alert' | 'tick' | 'heartbeat';

export interface SfxEvent {
  time: number;
  preset: SfxPreset;
}

export interface EpisodeSpec {
  meta: {
    id: string;
    title: string;
    width: number;
    height: number;
    fps: number;
    duration: number;
  };
  audio: {
    voiceoverPath: string;
    musicPath?: string;
    musicVolume: number;
    sfxEvents: SfxEvent[];
  };
  scenes: SceneSpec[];
}

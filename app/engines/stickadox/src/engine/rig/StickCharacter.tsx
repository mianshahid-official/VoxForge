import React from 'react';
import { COLORS } from '../tokens';
import type { CharacterPlacement, CharacterPose, CharacterPreset } from '../types';

interface StickCharacterProps {
  placement: CharacterPlacement;
  localT: number;
  backgroundOnly?: boolean;
  wordTimings?: Array<{ word: string; start: number; end: number }>;
}

const isWordSpeaking = (t: number, wordTimings?: Array<{ word: string; start: number; end: number }>): boolean => {
  if (!wordTimings || wordTimings.length === 0) return true;
  return wordTimings.some((w) => t >= w.start && t <= w.end);
};

export interface PresetStyle {
  primary: string;
  far: string;
  helmet?: boolean;
  backpack?: boolean;
  rifle?: boolean;
  satchel?: boolean;
  hood?: boolean;
  bun?: boolean;
  capColor?: string;
  ponytail?: boolean;
  dress?: boolean;
  alienDiamond?: boolean;
  tieColor?: string;
  glasses?: boolean;
  glassesColor?: string;
  roundGlasses?: boolean;
  waistcoatColor?: string;
  brassButtons?: boolean;
  scarfColor?: string;
  hairPart?: boolean;
  scroll?: boolean;
  quill?: boolean;
}

export const PRESET_STYLES: Record<CharacterPreset, PresetStyle> = {
  protagonist_orange: {
    primary: COLORS.protagonistHoodie,
    far: COLORS.protagonistHoodieFar,
    hood: true,
  },
  soldier_olive: {
    primary: COLORS.soldierOlive,
    far: COLORS.soldierOliveFar,
    helmet: true,
    backpack: true,
    rifle: true,
  },
  tommy_khaki: {
    primary: COLORS.soldierKhaki,
    far: COLORS.soldierKhakiFar,
    helmet: true,
    backpack: true,
  },
  engineer_blue: {
    primary: COLORS.engineerBlue,
    far: COLORS.engineerBlueFar,
    helmet: true,
    backpack: true,
    satchel: true,
  },
  scientist_bun: {
    primary: COLORS.scientistCoat,
    far: COLORS.scientistCoatFar,
    bun: true,
  },
  tech_yellow_cap: {
    primary: '#232938',
    far: '#161A24',
    capColor: '#E5B83B',
  },
  guard_white_cap: {
    primary: '#232938',
    far: '#161A24',
    capColor: '#DDE3EE',
  },
  woman_yellow: {
    primary: COLORS.womanYellow,
    far: COLORS.womanYellowFar,
    ponytail: true,
    dress: true,
  },
  alien_cyan: {
    primary: COLORS.alienBody,
    far: '#060A10',
    alienDiamond: true,
  },
  office_coworker: {
    primary: '#3B5978',
    far: '#25394D',
    tieColor: '#C94B3B',
    capColor: '#36B368',
  },
  teacher_glasses: {
    primary: '#8B495C',
    far: '#592D3A',
    bun: true,
    glasses: true,
    dress: true,
  },
  student_casual: {
    primary: '#3C7A72',
    far: '#244D47',
    hood: true,
  },
  executive_suit: {
    primary: '#232A3B',
    far: '#141824',
    tieColor: '#FFBA6B',
  },
  partner_purple: {
    primary: '#8E62B8',
    far: '#5A3B78',
    bun: true,
    dress: true,
  },
  scholar_historian: {
    primary: '#223b5c',
    far: '#16263d',
    waistcoatColor: '#f0e6d2',
    brassButtons: true,
    scarfColor: '#9e2634',
    hairPart: true,
    glasses: true,
    glassesColor: '#c99b2e',
    roundGlasses: true,
    scroll: true,
    quill: true,
  },
};

interface PoseAngles {
  bodyTilt: number;
  bodyBob: number;
  headNod: number;
  nearArmUpper: number;
  nearArmLower: number;
  farArmUpper: number;
  farArmLower: number;
  nearLegUpper: number;
  nearLegLower: number;
  farLegUpper: number;
  farLegLower: number;
}

/**
 * In limbEnd(x, y, angleDeg, len): 0 deg = straight down (+Y), +90 deg = FORWARD (+X), -90 deg = BACKWARD (-X).
 * Human elbows bend ONLY forward (+), human knees bend ONLY backward (-).
 */
function getPoseAngles(pose: CharacterPose, localT: number, talking: boolean): PoseAngles {
  const gesture = talking ? Math.sin(localT * 6.5) * 10 : Math.sin(localT * 2.8) * 4;
  const nod = talking ? Math.sin(localT * 5.0) * 3.5 : Math.sin(localT * 2.0) * 1.5;

  switch (pose) {
    case 'walk': {
      const s = Math.sin(localT * 7.2);
      const c = Math.cos(localT * 7.2);
      return {
        bodyTilt: 5,
        bodyBob: Math.abs(c) * -5,
        headNod: nod,
        nearArmUpper: -s * 28,
        nearArmLower: 20 + Math.max(0, s) * 18,
        farArmUpper: s * 28,
        farArmLower: 20 + Math.max(0, -s) * 18,
        nearLegUpper: s * 30,
        nearLegLower: -Math.max(0, -s) * 30 - 4,
        farLegUpper: -s * 30,
        farLegLower: -Math.max(0, s) * 30 - 4,
      };
    }
    case 'run': {
      const s = Math.sin(localT * 11.0);
      const c = Math.cos(localT * 11.0);
      return {
        bodyTilt: 14,
        bodyBob: Math.abs(c) * -7,
        headNod: 4,
        nearArmUpper: -s * 44,
        nearArmLower: 68,
        farArmUpper: s * 44,
        farArmLower: 68,
        nearLegUpper: s * 44,
        nearLegLower: -16 - Math.max(0, -s) * 44,
        farLegUpper: -s * 44,
        farLegLower: -16 - Math.max(0, s) * 44,
      };
    }
    case 'swim': {
      const s = Math.sin(localT * 4.5);
      return {
        bodyTilt: 12,
        bodyBob: Math.sin(localT * 2.5) * 6,
        headNod: 0,
        nearArmUpper: 50 + s * 22,
        nearArmLower: 35,
        farArmUpper: 50 - s * 22,
        farArmLower: 35,
        nearLegUpper: s * 22,
        nearLegLower: -18,
        farLegUpper: -s * 22,
        farLegLower: -18,
      };
    }
    case 'float_back': {
      return {
        bodyTilt: -68,
        bodyBob: Math.sin(localT * 2.0) * 5,
        headNod: 0,
        nearArmUpper: 24 + Math.sin(localT * 1.8) * 6,
        nearArmLower: 14,
        farArmUpper: 12,
        farArmLower: 12,
        nearLegUpper: 10 + Math.sin(localT * 2.2) * 8,
        nearLegLower: -14,
        farLegUpper: -6 - Math.sin(localT * 2.2) * 8,
        farLegLower: -12,
      };
    }
    case 'crawl': {
      const s = Math.sin(localT * 5.0);
      return {
        bodyTilt: 68,
        bodyBob: 45,
        headNod: -10,
        nearArmUpper: 45 + s * 18,
        nearArmLower: 35,
        farArmUpper: 45 - s * 18,
        farArmLower: 35,
        nearLegUpper: -20 - s * 20,
        nearLegLower: -65,
        farLegUpper: -20 + s * 20,
        farLegLower: -65,
      };
    }
    case 'point': {
      return {
        bodyTilt: 3,
        bodyBob: Math.sin(localT * 2.6) * 2.5,
        headNod: nod,
        nearArmUpper: 86 + Math.sin(localT * 4) * 4,
        nearArmLower: 4,
        farArmUpper: -8,
        farArmLower: 20,
        nearLegUpper: -4,
        nearLegLower: -4,
        farLegUpper: 6,
        farLegLower: -4,
      };
    }
    case 'wave': {
      const w = Math.sin(localT * 8.0) * 18;
      return {
        bodyTilt: 0,
        bodyBob: Math.sin(localT * 3.5) * 3,
        headNod: Math.sin(localT * 3.5) * 3,
        nearArmUpper: 128,
        nearArmLower: 24 + w,
        farArmUpper: -6,
        farArmLower: 20,
        nearLegUpper: -4,
        nearLegLower: -4,
        farLegUpper: 6,
        farLegLower: -4,
      };
    }
    case 'sit': {
      const sway = Math.sin(localT * 2.2) * 2.5;
      return {
        bodyTilt: -3 + sway * 0.4,
        bodyBob: 26 + Math.sin(localT * 2.4) * 2,
        headNod: nod,
        nearArmUpper: 14 + gesture * 0.4,
        nearArmLower: 48,
        farArmUpper: 8 - gesture * 0.3,
        farArmLower: 42,
        nearLegUpper: 84,
        nearLegLower: -86,
        farLegUpper: 78,
        farLegLower: -82,
      };
    }
    case 'panic': {
      const jitter = Math.sin(localT * 18) * 6;
      return {
        bodyTilt: -4 + Math.sin(localT * 14) * 2.5,
        bodyBob: Math.sin(localT * 12) * 3.5,
        headNod: Math.sin(localT * 16) * 4,
        nearArmUpper: 116 + jitter,
        nearArmLower: 98,
        farArmUpper: 104 - jitter,
        farArmLower: 92,
        nearLegUpper: -6,
        nearLegLower: -6,
        farLegUpper: 8,
        farLegLower: -6,
      };
    }
    case 'idle':
    default: {
      const breathe = Math.sin(localT * 2.8) * 3;
      return {
        bodyTilt: Math.sin(localT * 1.9) * 1.5,
        bodyBob: breathe,
        headNod: nod,
        nearArmUpper: -6 + gesture * 0.5,
        nearArmLower: 24 + Math.abs(gesture) * 0.5,
        farArmUpper: 10 - gesture * 0.3,
        farArmLower: 18,
        nearLegUpper: -4,
        nearLegLower: -4,
        farLegUpper: 6,
        farLegLower: -4,
      };
    }
  }
}

function degToRad(deg: number): number {
  return (deg * Math.PI) / 180;
}

function limbEnd(x: number, y: number, angleDeg: number, len: number): { x: number; y: number } {
  const rad = degToRad(angleDeg);
  return {
    x: x + Math.sin(rad) * len,
    y: y + Math.cos(rad) * len,
  };
}

export const StickCharacter: React.FC<StickCharacterProps> = ({
  placement,
  localT,
  backgroundOnly = false,
  wordTimings,
}) => {
  const style = PRESET_STYLES[placement.preset];
  const talking = placement.mouthMode === 'talk_cadence' && isWordSpeaking(localT, wordTimings);
  const angles = getPoseAngles(placement.pose, localT, talking);
  const flipX = placement.facing === 'left' ? -1 : 1;

  // Stickadox reference proportions: ~1:3.5 head-to-height, weighty 16px limbs, shaped torso
  const shoulder = { x: 0, y: -24 };
  const hip = { x: 0, y: 50 };
  const headCenter = { x: 0, y: -72 };
  const headRadius = 44;

  const armUpperLen = 42;
  const armLowerLen = 40;
  const legUpperLen = 66;
  const legLowerLen = 68;

  const farElbow = limbEnd(shoulder.x - 4, shoulder.y + 4, angles.farArmUpper, armUpperLen);
  const farHand = limbEnd(
    farElbow.x,
    farElbow.y,
    angles.farArmUpper + angles.farArmLower,
    armLowerLen
  );

  const nearElbow = limbEnd(shoulder.x + 4, shoulder.y + 4, angles.nearArmUpper, armUpperLen);
  const nearHand = limbEnd(
    nearElbow.x,
    nearElbow.y,
    angles.nearArmUpper + angles.nearArmLower,
    armLowerLen
  );

  const farKnee = limbEnd(hip.x - 5, hip.y, angles.farLegUpper, legUpperLen);
  const farFoot = limbEnd(farKnee.x, farKnee.y, angles.farLegUpper + angles.farLegLower, legLowerLen);

  const nearKnee = limbEnd(hip.x + 5, hip.y, angles.nearLegUpper, legUpperLen);
  const nearFoot = limbEnd(
    nearKnee.x,
    nearKnee.y,
    angles.nearLegUpper + angles.nearLegLower,
    legLowerLen
  );

  const terrorJitterX =
    placement.expression === 'terrified'
      ? Math.floor(localT * 15) % 2 === 0
        ? 1.2
        : -1.2
      : 0;

  const rimRight =
    (placement.rimSide === 'right' && flipX === 1) ||
    (placement.rimSide === 'left' && flipX === -1);

  const nearLimbColor = '#0D1017';
  const farLimbColor = '#05070C';

  // 3/4 Side-Profile Face Offset (shifted toward +X front edge of head)
  const leftEyeX = 4;
  const rightEyeX = 24;
  const mouthX = 14;
  const eyeY = headCenter.y - 3;

  const renderMouth = () => {
    const mY = headCenter.y + 15;
    const mode = placement.mouthMode;
    if (mode === 'talk_cadence') {
      if (!talking) {
        return (
          <line
            x1={mouthX - 7}
            y1={mY}
            x2={mouthX + 7}
            y2={mY}
            stroke="#FFFFFF"
            strokeWidth={3.2}
            strokeLinecap="round"
          />
        );
      }
      const open = Math.floor(localT * 10) % 2 === 0;
      return open ? (
        <circle cx={mouthX} cy={mY} r={4.6} fill="#FFFFFF" />
      ) : (
        <ellipse cx={mouthX} cy={mY} rx={5.0} ry={2.4} fill="#FFFFFF" />
      );
    }
    switch (mode) {
      case 'smile':
        return (
          <path
            d={`M ${mouthX - 8} ${mY - 2} Q ${mouthX} ${mY + 8} ${mouthX + 8} ${mY - 2}`}
            fill="none"
            stroke="#FFFFFF"
            strokeWidth={3.2}
            strokeLinecap="round"
          />
        );
      case 'frown':
        return (
          <path
            d={`M ${mouthX - 8} ${mY + 5} Q ${mouthX} ${mY - 5} ${mouthX + 8} ${mY + 5}`}
            fill="none"
            stroke="#FFFFFF"
            strokeWidth={3.2}
            strokeLinecap="round"
          />
        );
      case 'o_gasp':
        return <circle cx={mouthX} cy={mY} r={4.8} fill="#FFFFFF" />;
      case 'squiggle':
        return (
          <path
            d={`M ${mouthX - 8} ${mY} Q ${mouthX - 4} ${mY - 4} ${mouthX} ${mY} T ${mouthX + 8} ${mY}`}
            fill="none"
            stroke="#FFFFFF"
            strokeWidth={3}
            strokeLinecap="round"
          />
        );
      case 'closed':
      default:
        return (
          <line
            x1={mouthX - 6}
            y1={mY}
            x2={mouthX + 6}
            y2={mY}
            stroke="#FFFFFF"
            strokeWidth={3}
            strokeLinecap="round"
          />
        );
    }
  };

  const renderEyebrows = () => {
    const exp = placement.expression;
    if (exp === 'alien' || exp === 'neutral' || exp === 'happy') return null;
    const baseY = headCenter.y - 16;
    const yOffset = exp === 'shocked' ? -3 : 0;
    let leftRot = 0;
    let rightRot = 0;
    if (exp === 'shocked') {
      leftRot = -10;
      rightRot = 10;
    } else if (exp === 'angry') {
      leftRot = 18;
      rightRot = -18;
    } else if (exp === 'sad' || exp === 'terrified') {
      leftRot = -18;
      rightRot = 18;
    }
    return (
      <>
        <rect
          x={leftEyeX - 6}
          y={baseY + yOffset}
          width={12}
          height={2.8}
          rx={1.4}
          fill="#FFFFFF"
          transform={`rotate(${leftRot} ${leftEyeX} ${baseY + yOffset + 1.4})`}
        />
        <rect
          x={rightEyeX - 6}
          y={baseY + yOffset}
          width={12}
          height={2.8}
          rx={1.4}
          fill="#FFFFFF"
          transform={`rotate(${rightRot} ${rightEyeX} ${baseY + yOffset + 1.4})`}
        />
      </>
    );
  };

  const filterId = `alien-glow-${placement.id}`;

  return (
    <g
      transform={`translate(${placement.x}, ${placement.y + angles.bodyBob}) scale(${
        placement.scale * flipX
      }, ${placement.scale}) rotate(${angles.bodyTilt})`}
    >
      <defs>
        <filter id={filterId} x="-50%" y="-50%" width="200%" height="200%">
          <feGaussianBlur stdDeviation="4" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      {/* Backpack behind torso */}
      {style.backpack && (
        <rect
          x={-28}
          y={-14}
          width={22}
          height={54}
          rx={7}
          fill={style.far}
          stroke="#0A0D14"
          strokeWidth={2}
        />
      )}

      {/* Far Leg + Capsule Shoe & Far Arm (16px weighty black limbs) */}
      <path
        d={`M ${hip.x - 5} ${hip.y} L ${farKnee.x} ${farKnee.y} L ${farFoot.x} ${farFoot.y}`}
        fill="none"
        stroke={farLimbColor}
        strokeWidth={15}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <rect
        x={farFoot.x - 6}
        y={farFoot.y - 5}
        width={25}
        height={11}
        rx={5.5}
        fill={farLimbColor}
      />
      {/* Far Arm (behind torso) */}
      {style.scroll && !backgroundOnly && (
        <g transform={`translate(${farHand.x}, ${farHand.y}) rotate(${-14 + Math.sin(localT * 2.1) * 4})`}>
          <rect x={-10} y={-22} width={14} height={36} rx={5} fill="#efe3c6" stroke="#8b6f47" strokeWidth={1.6} />
          <ellipse cx={-3} cy={-22} rx={7} ry={3} fill="#d7c39a" stroke="#8b6f47" strokeWidth={1.2} />
          <rect x={-10} y={-6} width={14} height={4.5} fill="#9e2634" />
        </g>
      )}
      <path
        d={`M ${shoulder.x - 4} ${shoulder.y + 4} L ${farElbow.x} ${farElbow.y} L ${farHand.x} ${farHand.y}`}
        fill="none"
        stroke={farLimbColor}
        strokeWidth={14}
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* Shaped Hoodie / Jacket Torso (~44px broad shoulders, tapered hem) or A-Line Dress */}
      {style.dress ? (
        <>
          <polygon
            points="-18,-26 18,-26 30,64 -30,64"
            fill={style.primary}
            stroke={style.primary}
            strokeWidth={6}
            strokeLinejoin="round"
          />
          <line
            x1={rimRight ? 18 : -18}
            y1={-26}
            x2={rimRight ? 30 : -30}
            y2={64}
            stroke={placement.rimColor}
            strokeWidth={2.5}
            strokeLinecap="round"
            opacity={0.85}
          />
        </>
      ) : (
        <>
          <path
            d="M -21 -26 Q 0 -30 21 -26 L 19 46 Q 0 56 -19 46 Z"
            fill={style.primary}
          />
          {/* Full-Body Torso Rim Light */}
          <path
            d={rimRight ? 'M 21 -26 L 19 46' : 'M -21 -26 L -19 46'}
            fill="none"
            stroke={placement.rimColor}
            strokeWidth={2.6}
            strokeLinecap="round"
            opacity={0.88}
          />
        </>
      )}

      {/* Hoodie back-of-neck hood contour */}
      {style.hood && (
        <path
          d="M -25 -28 Q -34 -14 -16 -9 L 12 -14 Q 10 -28 -25 -28 Z"
          fill={style.primary}
        />
      )}

      {/* Engineer Satchel */}
      {style.satchel && (
        <line
          x1={-14}
          y1={-18}
          x2={16}
          y2={54}
          stroke="#2C3A47"
          strokeWidth={5}
          strokeLinecap="round"
        />
      )}

      {/* Alien glowing chest diamond */}
      {style.alienDiamond && (
        <polygon
          points="0,2 9,16 0,30 -9,16"
          fill={COLORS.alienGlow}
          filter={`url(#${filterId})`}
        />
      )}

      {/* Necktie for office/executive */}
      {style.tieColor && (
        <polygon points="2,-18 7,4 2,34 -3,4" fill={style.tieColor} opacity={0.95} />
      )}

      {/* Historian waistcoat, brass buttons & swaying burgundy scarf */}
      {style.waistcoatColor && (
        <polygon points="-9,-20 9,-20 11,48 -11,48" fill={style.waistcoatColor} opacity={0.96} />
      )}
      {style.brassButtons && (
        <g fill="#c99b2e">
          <circle cx={0} cy={-2} r={2.8} />
          <circle cx={0} cy={14} r={2.8} />
          <circle cx={0} cy={30} r={2.8} />
        </g>
      )}
      {style.scarfColor && (
        <g>
          <path
            d={`M -20 -20 Q 0 -10 20 -20 L 18 -9 Q 0 1 -18 -9 Z`}
            fill={style.scarfColor}
          />
          <path
            d={`M 6 -12 Q ${12 + Math.sin(localT * 3.2) * 6} ${12} ${16 + Math.sin(localT * 3.2) * 11} ${36} L ${6 + Math.sin(localT * 3.2) * 9} ${38} Q ${4 + Math.sin(localT * 3.2) * 5} ${16} -2 -10 Z`}
            fill={style.scarfColor}
            opacity={0.95}
          />
        </g>
      )}

      {/* Life Ring around waist */}
      {placement.lifeRing && (
        <g transform={`translate(0, ${hip.y - 16})`}>
          <ellipse cx={0} cy={0} rx={36} ry={12} fill="#F4F6FA" stroke="#D95338" strokeWidth={7} />
          <path d="M -26 -5 L -16 -9 M 16 -9 L 26 -5" stroke="#D95338" strokeWidth={6} />
        </g>
      )}

      {/* Near Leg + Capsule Shoe & Rim Highlight (16px weighty black limbs) */}
      <path
        d={`M ${hip.x + 5} ${hip.y} L ${nearKnee.x} ${nearKnee.y} L ${nearFoot.x} ${nearFoot.y}`}
        fill="none"
        stroke={nearLimbColor}
        strokeWidth={16}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* Leg Rim Light */}
      <path
        d={`M ${hip.x + (rimRight ? 11 : -1)} ${hip.y + 4} L ${
          nearKnee.x + (rimRight ? 6 : -6)
        } ${nearKnee.y} L ${nearFoot.x + (rimRight ? 6 : -6)} ${nearFoot.y}`}
        fill="none"
        stroke={placement.rimColor}
        strokeWidth={2.2}
        strokeLinecap="round"
        opacity={0.78}
      />
      {/* Capsule Shoe (26x11px) + Top Rim Highlight */}
      <rect
        x={nearFoot.x - 6}
        y={nearFoot.y - 5}
        width={26}
        height={11}
        rx={5.5}
        fill={nearLimbColor}
      />
      <line
        x1={nearFoot.x - 1}
        y1={nearFoot.y - 5}
        x2={nearFoot.x + 17}
        y2={nearFoot.y - 5}
        stroke={placement.rimColor}
        strokeWidth={2}
        strokeLinecap="round"
        opacity={0.85}
      />

      {/* Rifle for soldier_olive */}
      {style.rifle && (
        <g transform={`translate(${nearHand.x}, ${nearHand.y}) rotate(-18)`}>
          <rect x={-18} y={-4} width={66} height={6} rx={2} fill="#1E242E" />
          <rect x={-26} y={-2} width={14} height={9} rx={2} fill="#4E3824" />
        </g>
      )}

      {/* White feather quill in front gesturing hand */}
      {style.quill && !backgroundOnly && (
        <g transform={`translate(${nearHand.x}, ${nearHand.y}) rotate(${-28 + Math.sin(localT * 2.8) * 7})`}>
          <path d="M 0 2 Q 6 -18 22 -42 Q 16 -14 0 2 Z" fill="#f7f4ec" stroke="#c8bfa8" strokeWidth={1.2} />
          <line x1={-4} y1={8} x2={20} y2={-38} stroke="#6b563b" strokeWidth={1.8} strokeLinecap="round" />
        </g>
      )}

      {/* Near Arm (15px) + Rim Light */}
      <path
        d={`M ${shoulder.x + 4} ${shoulder.y + 4} L ${nearElbow.x} ${nearElbow.y} L ${nearHand.x} ${nearHand.y}`}
        fill="none"
        stroke={nearLimbColor}
        strokeWidth={15}
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* Head (supports headTilt + nod) */}
      <g
        transform={`translate(${headCenter.x}, 0) rotate(${
          (placement.headTilt ?? 0) + angles.headNod
        } 0 ${headCenter.y})`}
      >
        {/* Hair Bun (behind head) */}
        {style.bun && <circle cx={-18} cy={headCenter.y - 40} r={16} fill="#0D1017" />}

        {/* Ponytail (behind head) */}
        {style.ponytail && (
          <path
            d={`M -32 ${headCenter.y - 16} Q -54 ${headCenter.y - 4} -48 ${headCenter.y + 28}`}
            fill="none"
            stroke="#0D1017"
            strokeWidth={13}
            strokeLinecap="round"
          />
        )}

        <circle cx={0} cy={headCenter.y} r={headRadius} fill="#0D1017" />

        {/* Neat parted brown hair for scholar_historian */}
        {style.hairPart && (
          <path
            d={`M ${-headRadius + 2} ${headCenter.y - 6} Q ${-headRadius - 2} ${headCenter.y - headRadius - 4} 0 ${headCenter.y - headRadius - 2} Q ${headRadius + 2} ${headCenter.y - headRadius - 4} ${headRadius - 2} ${headCenter.y - 8} Q 14 ${headCenter.y - 26} -4 ${headCenter.y - 18} Q -18 ${headCenter.y - 24} ${-headRadius + 2} ${headCenter.y - 6} Z`}
            fill="#5a3b26"
          />
        )}

        {/* Flush Head Rim Light Arc */}
        {rimRight ? (
          <path
            d={`M 4 ${headCenter.y - headRadius} A ${headRadius} ${headRadius} 0 0 1 ${headRadius} ${
              headCenter.y - 2
            }`}
            fill="none"
            stroke={placement.rimColor}
            strokeWidth={3}
            strokeLinecap="round"
          />
        ) : (
          <path
            d={`M -4 ${headCenter.y - headRadius} A ${headRadius} ${headRadius} 0 0 0 ${-headRadius} ${
              headCenter.y - 2
            }`}
            fill="none"
            stroke={placement.rimColor}
            strokeWidth={3}
            strokeLinecap="round"
          />
        )}

        {/* WWII Mesh Helmet */}
        {style.helmet && (
          <g>
            <path
              d={`M -44 ${headCenter.y - 16} C -45 ${headCenter.y - 54}, 45 ${headCenter.y - 54}, 44 ${headCenter.y - 16} Z`}
              fill={style.primary}
              stroke="#0B0E14"
              strokeWidth={2}
            />
            <path
              d={`M -47 ${headCenter.y - 16} L 47 ${headCenter.y - 16}`}
              stroke={style.far}
              strokeWidth={4}
              strokeLinecap="round"
            />
          </g>
        )}

        {/* Baseball Cap */}
        {style.capColor && (
          <g>
            <path
              d={`M -40 ${headCenter.y - 18} C -38 ${headCenter.y - 50}, 38 ${headCenter.y - 50}, 40 ${headCenter.y - 18} Z`}
              fill={style.capColor}
            />
            <path
              d={`M 12 ${headCenter.y - 18} L 52 ${headCenter.y - 14}`}
              stroke={style.capColor}
              strokeWidth={6}
              strokeLinecap="round"
            />
          </g>
        )}

        {/* 3/4 Profile Eyes */}
        {backgroundOnly ? (
          <>
            <circle cx={leftEyeX} cy={eyeY} r={4.5} fill="#FFFFFF" />
            <circle cx={rightEyeX} cy={eyeY} r={4.5} fill="#FFFFFF" />
          </>
        ) : placement.expression === 'alien' ? (
          <g filter={`url(#${filterId})`}>
            <path
              d={`M ${leftEyeX - 8} ${eyeY - 5} Q ${leftEyeX + 2} ${eyeY - 9} ${leftEyeX + 6} ${
                eyeY + 1
              } Q ${leftEyeX - 2} ${eyeY + 7} ${leftEyeX - 8} ${eyeY - 5} Z`}
              fill={COLORS.alienGlow}
            />
            <path
              d={`M ${rightEyeX + 6} ${eyeY - 5} Q ${rightEyeX - 4} ${eyeY - 9} ${rightEyeX - 8} ${
                eyeY + 1
              } Q ${rightEyeX} ${eyeY + 7} ${rightEyeX + 6} ${eyeY - 5} Z`}
              fill={COLORS.alienGlow}
            />
          </g>
        ) : placement.expression === 'shocked' || placement.expression === 'terrified' ? (
          <>
            <circle cx={leftEyeX} cy={eyeY} r={7.5} fill="#FFFFFF" />
            <circle cx={rightEyeX} cy={eyeY} r={7.5} fill="#FFFFFF" />
            <circle cx={leftEyeX + 1.5 + terrorJitterX} cy={eyeY} r={2.2} fill="#0B0E14" />
            <circle cx={rightEyeX + 1.5 + terrorJitterX} cy={eyeY} r={2.2} fill="#0B0E14" />
          </>
        ) : (
          <>
            <circle cx={leftEyeX} cy={eyeY} r={5.8} fill="#FFFFFF" />
            <circle cx={rightEyeX} cy={eyeY} r={5.8} fill="#FFFFFF" />
            {placement.expression === 'sad' && (
              <>
                <rect x={leftEyeX - 7} y={eyeY - 8} width={14} height={4.5} fill="#0D1017" />
                <rect x={rightEyeX - 7} y={eyeY - 8} width={14} height={4.5} fill="#0D1017" />
              </>
            )}
          </>
        )}

        {!backgroundOnly && renderEyebrows()}
        {style.glasses && !backgroundOnly && (
          style.roundGlasses ? (
            <g stroke={style.glassesColor || '#c99b2e'} strokeWidth={2.4} fill="rgba(255,248,225,0.14)">
              <circle cx={leftEyeX} cy={eyeY - 1} r={9} />
              <circle cx={rightEyeX} cy={eyeY - 1} r={9} />
              <line x1={leftEyeX + 9} y1={eyeY - 1} x2={rightEyeX - 9} y2={eyeY - 1} />
            </g>
          ) : (
            <g stroke={style.glassesColor || '#DDE3EE'} strokeWidth={2.2} fill="none">
              <rect x={leftEyeX - 9} y={eyeY - 9} width={18} height={15} rx={4} />
              <rect x={rightEyeX - 9} y={eyeY - 9} width={18} height={15} rx={4} />
              <line x1={leftEyeX + 9} y1={eyeY - 2} x2={rightEyeX - 9} y2={eyeY - 2} />
            </g>
          )
        )}
        {!backgroundOnly && renderMouth()}

        {/* Sweat Drop */}
        {placement.sweat && (
          <path
            d={`M -20 ${headCenter.y - 22 + ((localT * 14) % 8)} Q -15 ${
              headCenter.y - 14 + ((localT * 14) % 8)
            } -20 ${headCenter.y - 11 + ((localT * 14) % 8)} Q -25 ${
              headCenter.y - 14 + ((localT * 14) % 8)
            } -20 ${headCenter.y - 22 + ((localT * 14) % 8)} Z`}
            fill="#6CE5FF"
            opacity={0.9}
          />
        )}

        {/* Tears */}
        {placement.tears && (
          <>
            <circle cx={leftEyeX} cy={eyeY + 8 + ((localT * 18) % 14)} r={2.6} fill="#6CE5FF" />
            <circle cx={rightEyeX} cy={eyeY + 8 + ((localT * 18) % 14)} r={2.6} fill="#6CE5FF" />
          </>
        )}
      </g>
    </g>
  );
};

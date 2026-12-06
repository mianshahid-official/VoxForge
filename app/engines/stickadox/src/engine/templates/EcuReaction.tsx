import React from 'react';
import { EnvironmentLayer } from '../backgrounds/EnvironmentLayer';
import { ParticlesLayer } from '../backgrounds/ParticlesLayer';
import { RippleRings } from '../effects/RippleRings';
import { applyEase, clamp, evalTargetTracks } from '../math';
import { PRESET_STYLES } from '../rig/StickCharacter';
import { COLORS, FONTS, STAGE } from '../tokens';
import type { CharacterPlacement, SceneSpec } from '../types';

interface TemplateProps {
  scene: SceneSpec;
  localT: number;
  hideBackground?: boolean;
}

const isWordSpeaking = (t: number, wordTimings?: Array<{ word: string; start: number; end: number }>): boolean => {
  if (!wordTimings || wordTimings.length === 0) return true;
  return wordTimings.some((w) => t >= w.start && t <= w.end);
};

const BustCharacter: React.FC<{
  ch: CharacterPlacement;
  localT: number;
  wordTimings?: Array<{ word: string; start: number; end: number }>;
}> = ({ ch, localT, wordTimings }) => {
  const style = PRESET_STYLES[ch.preset];
  const headX = 540;
  const headY = 1040;
  const r = 240;
  const flip = ch.facing === 'left' ? -1 : 1;

  const headBobY = Math.sin(localT * 2.8) * 5;
  const headTilt = Math.sin(localT * 2.0) * 1.6;

  const terrorJitterX =
    ch.expression === 'terrified' ? (Math.floor(localT * 15) % 2 === 0 ? 5 : -5) : 0;

  const isWideEyes = ch.expression === 'shocked' || ch.expression === 'terrified';
  const eyeR = isWideEyes ? 40 : 32;
  const eyeY = headY - 12;
  const leftEyeX = headX - 66 * flip;
  const rightEyeX = headX + 78 * flip;

  const renderMouth = () => {
    const mX = headX + 8 * flip;
    const mY = headY + 86;
    if (ch.mouthMode === 'talk_cadence') {
      const active = isWordSpeaking(localT, wordTimings);
      if (!active) {
        return (
          <line
            x1={mX - 34}
            y1={mY}
            x2={mX + 34}
            y2={mY}
            stroke="#FFFFFF"
            strokeWidth={13}
            strokeLinecap="round"
          />
        );
      }
      const open = Math.floor(localT * 10) % 2 === 0;
      return open ? (
        <circle cx={mX} cy={mY} r={22} fill="#FFFFFF" />
      ) : (
        <ellipse cx={mX} cy={mY} rx={26} ry={12} fill="#FFFFFF" />
      );
    }
    switch (ch.mouthMode) {
      case 'smile':
        return (
          <path
            d={`M ${mX - 42} ${mY - 10} Q ${mX} ${mY + 42} ${mX + 42} ${mY - 10}`}
            fill="none"
            stroke="#FFFFFF"
            strokeWidth={14}
            strokeLinecap="round"
          />
        );
      case 'frown':
        return (
          <path
            d={`M ${mX - 42} ${mY + 22} Q ${mX} ${mY - 22} ${mX + 42} ${mY + 22}`}
            fill="none"
            stroke="#FFFFFF"
            strokeWidth={14}
            strokeLinecap="round"
          />
        );
      case 'o_gasp':
        return <circle cx={mX} cy={mY} r={25} fill="#FFFFFF" />;
      case 'squiggle':
        return (
          <path
            d={`M ${mX - 44} ${mY} Q ${mX - 22} ${mY - 20} ${mX} ${mY} T ${mX + 44} ${mY}`}
            fill="none"
            stroke="#FFFFFF"
            strokeWidth={13}
            strokeLinecap="round"
          />
        );
      case 'closed':
      default:
        return (
          <line
            x1={mX - 34}
            y1={mY}
            x2={mX + 34}
            y2={mY}
            stroke="#FFFFFF"
            strokeWidth={13}
            strokeLinecap="round"
          />
        );
    }
  };

  const renderEyebrows = () => {
    // Only render subtle curved eyebrows for angry, sad, shocked, terrified (no thick blocks on neutral/happy)
    if (ch.expression === 'alien' || ch.expression === 'neutral' || ch.expression === 'happy') {
      return null;
    }
    const baseY = eyeY - 64;
    const yOff = ch.expression === 'shocked' ? -12 : 0;
    let lRot = 0;
    let rRot = 0;
    if (ch.expression === 'shocked') {
      lRot = -10;
      rRot = 10;
    } else if (ch.expression === 'angry') {
      lRot = 18;
      rRot = -18;
    } else if (ch.expression === 'sad' || ch.expression === 'terrified') {
      lRot = -18;
      rRot = 18;
    }
    const minEyeX = Math.min(leftEyeX, rightEyeX);
    const maxEyeX = Math.max(leftEyeX, rightEyeX);
    return (
      <>
        <rect
          x={minEyeX - 34}
          y={baseY + yOff}
          width={68}
          height={11}
          rx={5.5}
          fill="#FFFFFF"
          transform={`rotate(${lRot} ${minEyeX} ${baseY + yOff + 5.5})`}
        />
        <rect
          x={maxEyeX - 34}
          y={baseY + yOff}
          width={68}
          height={11}
          rx={5.5}
          fill="#FFFFFF"
          transform={`rotate(${rRot} ${maxEyeX} ${baseY + yOff + 5.5})`}
        />
      </>
    );
  };

  return (
    <g>
      {/* Wide rounded shoulders (peak behind chin) */}
      <path d="M 140 1920 C 180 1200, 900 1200, 940 1920 Z" fill={style.primary} />

      {/* Subtle 90px dark neck/chin shadow bridge */}
      <rect x={495} y={1240} width={90} height={85} rx={32} fill="#090B10" opacity={0.85} />

      {/* Sleek 7px Shoulder Rim Highlight */}
      {ch.rimSide === 'right' ? (
        <path
          d="M 675 1355 C 825 1435, 908 1625, 940 1920"
          fill="none"
          stroke={ch.rimColor}
          strokeWidth={7}
          strokeLinecap="round"
          opacity={0.85}
        />
      ) : (
        <path
          d="M 405 1355 C 255 1435, 172 1625, 140 1920"
          fill="none"
          stroke={ch.rimColor}
          strokeWidth={7}
          strokeLinecap="round"
          opacity={0.85}
        />
      )}

      {/* Clean hoodie collar / neck seam */}
      {style.hood && (
        <path d="M 405 1295 Q 540 1385 675 1295 Q 630 1255 450 1255 Z" fill={style.far} opacity={0.9} />
      )}

      {/* Necktie for office/executive bust */}
      {style.tieColor && (
        <polygon points="540,1320 572,1470 540,1920 508,1470" fill={style.tieColor} opacity={0.95} />
      )}

      {/* Hair bun behind head */}
      {style.bun && <circle cx={headX - 130 * flip} cy={headY - 218} r={78} fill="#0D1017" />}

      {/* Ponytail behind head */}
      {style.ponytail && (
        <path
          d={`M ${headX - 180 * flip} ${headY - 70} Q ${headX - 300 * flip} ${headY + 25} ${
            headX - 270 * flip
          } ${headY + 200}`}
          fill="none"
          stroke="#0D1017"
          strokeWidth={66}
          strokeLinecap="round"
        />
      )}

      {/* Large Centered Head (r = 240px at cy = 1040) */}
      <g transform={`translate(0, ${headBobY}) rotate(${headTilt} ${headX} ${headY})`}>
        <circle cx={headX} cy={headY} r={r} fill="#0D1017" />

        {/* Sleek 7px Head Rim-Light Arc */}
        {ch.rimSide === 'right' ? (
          <path
            d={`M ${headX + 16} ${headY - r} A ${r} ${r} 0 0 1 ${headX + r} ${headY - 16}`}
            fill="none"
            stroke={ch.rimColor}
            strokeWidth={7}
            strokeLinecap="round"
          />
        ) : (
          <path
            d={`M ${headX - 16} ${headY - r} A ${r} ${r} 0 0 0 ${headX - r} ${headY - 16}`}
            fill="none"
            stroke={ch.rimColor}
            strokeWidth={7}
            strokeLinecap="round"
          />
        )}

        {/* WWII Mesh Helmet */}
        {style.helmet && (
          <g>
            <path
              d={`M ${headX - 255} ${headY - 92} C ${headX - 265} ${headY - 335}, ${
                headX + 265
              } ${headY - 335}, ${headX + 255} ${headY - 92} Z`}
              fill={style.primary}
              stroke="#0B0E14"
              strokeWidth={9}
            />
            <path
              d={`M ${headX - 275} ${headY - 92} L ${headX + 275} ${headY - 92}`}
              stroke={style.far}
              strokeWidth={18}
              strokeLinecap="round"
            />
          </g>
        )}

        {/* Baseball Cap */}
        {style.capColor && (
          <g>
            <path
              d={`M ${headX - 234} ${headY - 96} C ${headX - 222} ${headY - 298}, ${
                headX + 222
              } ${headY - 298}, ${headX + 234} ${headY - 96} Z`}
              fill={style.capColor}
            />
            <path
              d={`M ${headX + 52 * flip} ${headY - 96} L ${headX + 305 * flip} ${headY - 78}`}
              stroke={style.capColor}
              strokeWidth={32}
              strokeLinecap="round"
            />
          </g>
        )}

        {/* Pure solid white eyes for neutral/happy/sad/angry; pupils ONLY for shocked/terrified */}
        <circle cx={leftEyeX} cy={eyeY} r={eyeR} fill={COLORS.charEyeWhite} />
        <circle cx={rightEyeX} cy={eyeY} r={eyeR} fill={COLORS.charEyeWhite} />
        {isWideEyes && (
          <>
            <circle cx={leftEyeX + 5 * flip + terrorJitterX} cy={eyeY} r={11} fill="#0B0E14" />
            <circle cx={rightEyeX + 5 * flip + terrorJitterX} cy={eyeY} r={11} fill="#0B0E14" />
          </>
        )}

        {ch.expression === 'sad' && (
          <>
            <rect x={leftEyeX - 38} y={eyeY - 40} width={76} height={22} fill="#0D1017" />
            <rect x={rightEyeX - 38} y={eyeY - 40} width={76} height={22} fill="#0D1017" />
          </>
        )}

        {style.glasses && (
          <g stroke="#DDE3EE" strokeWidth={11} fill="none">
            <rect x={Math.min(leftEyeX, rightEyeX) - 54} y={eyeY - 50} width={108} height={92} rx={18} />
            <rect x={Math.max(leftEyeX, rightEyeX) - 54} y={eyeY - 50} width={108} height={92} rx={18} />
            <line x1={headX - 15} y1={eyeY - 10} x2={headX + 15} y2={eyeY - 10} />
          </g>
        )}

        {renderEyebrows()}
        {renderMouth()}

        {ch.sweat && (
          <path
            d={`M ${headX + 170} ${headY - 115 + ((localT * 45) % 36)} Q ${headX + 200} ${
              headY - 65 + ((localT * 45) % 36)
            } ${headX + 170} ${headY - 45 + ((localT * 45) % 36)} Q ${headX + 140} ${
              headY - 65 + ((localT * 45) % 36)
            } ${headX + 170} ${headY - 115 + ((localT * 45) % 36)} Z`}
            fill="#6CE5FF"
            opacity={0.92}
          />
        )}

        {ch.tears && (
          <>
            <circle cx={leftEyeX} cy={eyeY + 54 + ((localT * 60) % 72)} r={12} fill="#6CE5FF" opacity={0.9} />
            <circle cx={rightEyeX} cy={eyeY + 54 + ((localT * 60) % 72)} r={12} fill="#6CE5FF" opacity={0.9} />
          </>
        )}
      </g>
    </g>
  );
};

export const EcuReaction: React.FC<TemplateProps> = ({ scene, localT, hideBackground = false }) => {
  const duration = Math.max(0.1, scene.end - scene.start);
  const cam = evalTargetTracks(scene.tracks, 'camera', localT, { scale: 1.0 });
  const pushScale = scene.tracks?.some((t) => t.targetId === 'camera' && t.prop === 'scale')
    ? cam.scale
    : 1.0 + 0.04 * (localT / duration);

  const popP = applyEase(clamp(localT / 0.25, 0, 1), 'backOut');
  const popScale = 0.78 + 0.22 * popP;
  const popOpacity = clamp(localT / 0.2, 0, 1);

  const tc = scene.hudConfig?.thoughtCloud as
    | { text: string; triggerOffset?: number; x?: number; y?: number; color?: string }
    | undefined;

  return (
    <div style={{ position: 'relative', width: STAGE.width, height: STAGE.height, overflow: 'hidden' }}>
      {!hideBackground && <EnvironmentLayer environment={scene.environment} localT={localT} blur />}

      <div
        style={{
          position: 'absolute',
          inset: 0,
          transform: `scale(${pushScale})`,
          transformOrigin: '540px 1040px',
        }}
      >
        <svg
          width={STAGE.width}
          height={STAGE.height}
          viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
          style={{ position: 'absolute', inset: 0 }}
        >
          <RippleRings ripplesAt={scene.ripplesAt} localT={localT} cx={540} cy={1040} />
          {(scene.characters ?? []).slice(0, 1).map((ch) => (
            <BustCharacter key={ch.id} ch={ch} localT={localT} wordTimings={scene.wordTimings} />
          ))}

          {tc && localT >= (tc.triggerOffset ?? 0) && (
            <g
              transform={`translate(${tc.x ?? 540}, ${tc.y ?? 570}) scale(${popScale})`}
              opacity={popOpacity}
            >
              <rect
                x={-230}
                y={-64}
                width={460}
                height={116}
                rx={28}
                fill="rgba(16, 20, 32, 0.94)"
                stroke={tc.color ?? COLORS.hudRed}
                strokeWidth={5}
              />
              <circle cx={-70} cy={72} r={15} fill="rgba(16,20,32,0.9)" stroke={tc.color ?? COLORS.hudRed} strokeWidth={4} />
              <circle cx={-98} cy={106} r={9} fill="rgba(16,20,32,0.9)" stroke={tc.color ?? COLORS.hudRed} strokeWidth={3} />
              <text
                x={0}
                y={8}
                textAnchor="middle"
                fill={tc.color ?? COLORS.hudRed}
                fontFamily={FONTS.display}
                fontWeight={900}
                fontSize={44}
                letterSpacing={2}
              >
                {tc.text}
              </text>
            </g>
          )}
        </svg>
      </div>

      {!hideBackground && <ParticlesLayer mode={scene.particleMode} localT={localT} />}

      {scene.calloutText && (
        <div
          style={{
            position: 'absolute',
            left: 64,
            right: 64,
            top: scene.calloutText.y,
            transform: `scale(${popScale})`,
            opacity: popOpacity,
            textAlign: 'center',
            fontFamily: FONTS.display,
            fontWeight: 900,
            fontSize: 60,
            letterSpacing: '3px',
            textTransform: 'uppercase',
            color: scene.calloutText.color,
            textShadow: '0 4px 20px rgba(0,0,0,0.85)',
            zIndex: 75,
          }}
        >
          {scene.calloutText.text}
        </div>
      )}

      {scene.countdownValue !== undefined && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 85,
            pointerEvents: 'none',
          }}
        >
          <div
            style={{
              fontFamily: FONTS.display,
              fontWeight: 900,
              fontSize: 220,
              color: scene.countdownValue <= 3 ? COLORS.hudRed : COLORS.hudGold,
              textShadow: '0 0 42px rgba(0,0,0,0.95)',
            }}
          >
            {scene.countdownValue}
          </div>
        </div>
      )}
    </div>
  );
};

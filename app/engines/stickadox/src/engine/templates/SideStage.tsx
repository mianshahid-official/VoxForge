import React from 'react';
import { EnvironmentLayer } from '../backgrounds/EnvironmentLayer';
import { ParticlesLayer } from '../backgrounds/ParticlesLayer';
import { RippleRings } from '../effects/RippleRings';
import { applyEase, clamp, evalTargetTracks } from '../math';
import { StickCharacter } from '../rig/StickCharacter';
import { COLORS, FONTS, STAGE } from '../tokens';
import type { SceneSpec } from '../types';

interface TemplateProps {
  scene: SceneSpec;
  localT: number;
  hideBackground?: boolean;
}

export const SideStage: React.FC<TemplateProps> = ({ scene, localT, hideBackground = false }) => {
  const duration = Math.max(0.1, scene.end - scene.start);
  const cam = evalTargetTracks(scene.tracks, 'camera', localT, { scale: 1.0, x: 0, y: 0 });
  const hasCamScale = scene.tracks?.some((t) => t.targetId === 'camera' && t.prop === 'scale');
  const camScale = hasCamScale ? cam.scale : 1.0 + 0.04 * (localT / duration);

  return (
    <div style={{ position: 'relative', width: STAGE.width, height: STAGE.height, overflow: 'hidden' }}>
      <div
        style={{
          position: 'absolute',
          inset: 0,
          transform: `translate(${cam.x}px, ${cam.y}px) scale(${camScale})`,
          transformOrigin: 'center center',
        }}
      >
        {!hideBackground && <EnvironmentLayer environment={scene.environment} localT={localT} />}

        <svg
          width={STAGE.width}
          height={STAGE.height}
          viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
          style={{ position: 'absolute', inset: 0, zIndex: 30 }}
        >
          <RippleRings ripplesAt={scene.ripplesAt} localT={localT} cx={540} cy={1260} />

          {/* Optional Thought Cloud / Panic HUD Icon */}
          {(() => {
            const tc = scene.hudConfig?.thoughtCloud as
              | { text: string; triggerOffset?: number; x?: number; y?: number; color?: string }
              | undefined;
            if (!tc || localT < (tc.triggerOffset ?? 0)) return null;
            const cx = tc.x ?? 680;
            const cy = tc.y ?? 780;
            const col = tc.color ?? COLORS.hudRed;
            return (
              <g transform={`translate(${cx}, ${cy})`}>
                <rect
                  x={-180}
                  y={-52}
                  width={360}
                  height={92}
                  rx={24}
                  fill="rgba(16, 20, 32, 0.92)"
                  stroke={col}
                  strokeWidth={4}
                />
                <circle cx={-60} cy={58} r={12} fill="rgba(16,20,32,0.9)" stroke={col} strokeWidth={3} />
                <circle cx={-82} cy={84} r={7} fill="rgba(16,20,32,0.9)" stroke={col} strokeWidth={2.5} />
                <text
                  x={0}
                  y={6}
                  textAnchor="middle"
                  fill={col}
                  fontFamily={FONTS.display}
                  fontWeight={900}
                  fontSize={34}
                  letterSpacing={2}
                >
                  {tc.text}
                </text>
              </g>
            );
          })()}

          {/* Optional Multiple Thought Clouds (e.g. BORING... above students) */}
          {Array.isArray(scene.hudConfig?.thoughtClouds) &&
            (
              scene.hudConfig?.thoughtClouds as Array<{
                text: string;
                x: number;
                y: number;
                color?: string;
              }>
            ).map((tc, idx) => (
              <g key={idx} transform={`translate(${tc.x}, ${tc.y})`}>
                <rect
                  x={-110}
                  y={-36}
                  width={220}
                  height={68}
                  rx={20}
                  fill="rgba(16, 20, 32, 0.9)"
                  stroke={tc.color ?? COLORS.hudCyan}
                  strokeWidth={3}
                />
                <text
                  x={0}
                  y={8}
                  textAnchor="middle"
                  fill={tc.color ?? COLORS.hudCyan}
                  fontFamily={FONTS.display}
                  fontWeight={800}
                  fontSize={24}
                >
                  {tc.text}
                </text>
              </g>
            ))}

          {/* Optional Crossed-Out Speech Icon (SPEECH IS REDUNDANT) */}
          {Boolean(scene.hudConfig?.speechRedundant) && (
            <g transform="translate(540, 740)">
              <rect x={-90} y={-55} width={180} height={110} rx={24} fill="rgba(16,20,32,0.88)" stroke="#FFFFFF" strokeWidth={5} />
              <circle cx={-32} cy={0} r={8} fill="#FFFFFF" />
              <circle cx={0} cy={0} r={8} fill="#FFFFFF" />
              <circle cx={32} cy={0} r={8} fill="#FFFFFF" />
              <line x1={-105} y1={-70} x2={105} y2={70} stroke={COLORS.hudRed} strokeWidth={12} strokeLinecap="round" />
            </g>
          )}

          {/* Optional Wall-Bouncing Thought Waves */}
          {Boolean(scene.hudConfig?.wallBounce) &&
            [0, 1, 2].map((i) => {
              const p = (localT * 0.8 + i * 0.33) % 1;
              return (
                <g key={i} opacity={0.65 * (1 - p * 0.5)}>
                  <path
                    d={`M ${220 - p * 180} 880 Q 120 1020 ${220 - p * 180} 1160`}
                    fill="none"
                    stroke={COLORS.hudCyan}
                    strokeWidth={4}
                    strokeDasharray="14 12"
                  />
                  <path
                    d={`M ${860 + p * 180} 880 Q 960 1020 ${860 + p * 180} 1160`}
                    fill="none"
                    stroke={COLORS.hudCyan}
                    strokeWidth={4}
                    strokeDasharray="14 12"
                  />
                </g>
              );
            })}

          {/* Optional Thought-Link Line connecting two characters' heads */}
          {(() => {
            const link = scene.hudConfig?.thoughtLink as
              | { fromX: number; fromY: number; toX: number; toY: number }
              | undefined;
            if (!link) return null;
            return (
              <line
                x1={link.fromX}
                y1={link.fromY}
                x2={link.toX}
                y2={link.toY}
                stroke={COLORS.hudCyan}
                strokeWidth={5}
                strokeDasharray="16 12"
                strokeDashoffset={-localT * 60}
                opacity={0.85}
              />
            );
          })()}

          {/* Optional Ground 30 FT Ring */}
          {Boolean(scene.hudConfig?.streetRing) && (
            <ellipse
              cx={540}
              cy={1420}
              rx={420}
              ry={90}
              fill="rgba(108, 229, 255, 0.08)"
              stroke={COLORS.hudCyan}
              strokeWidth={5}
              strokeDasharray="18 12"
            />
          )}

          {/* Optional Fracture Line (Marriages fracture) */}
          {Boolean(scene.hudConfig?.fractureLine) && (
            <path
              d="M 540 540 L 518 740 L 562 930 L 520 1160 L 552 1420"
              fill="none"
              stroke={COLORS.hudRed}
              strokeWidth={7}
              strokeLinecap="round"
            />
          )}

          {/* Optional Thought Waves Bouncing Off Walls */}
          {Boolean(scene.hudConfig?.thoughtWaves) &&
            [0, 1, 2].map((i) => {
              const p = ((localT * 0.7 + i * 0.33) % 1);
              return (
                <circle
                  key={i}
                  cx={540}
                  cy={1060}
                  r={140 + p * 380}
                  fill="none"
                  stroke={COLORS.hudCyan}
                  strokeWidth={2.5}
                  opacity={0.45 * (1 - p)}
                  strokeDasharray="16 14"
                />
              );
            })}

          {(scene.characters ?? []).map((ch) => {
            const tr = evalTargetTracks(scene.tracks, ch.id, localT, {
              x: ch.x,
              y: ch.y,
              scale: ch.scale,
            });
            return (
              <StickCharacter
                key={ch.id}
                placement={{
                  ...ch,
                  x: tr.x,
                  y: tr.y,
                  scale: tr.scale,
                }}
                localT={localT}
                wordTimings={scene.wordTimings}
              />
            );
          })}
        </svg>
      </div>

      {!hideBackground && <ParticlesLayer mode={scene.particleMode} localT={localT} />}

      {scene.calloutText && (() => {
        const popP = applyEase(clamp(localT / 0.25, 0, 1), 'backOut');
        const popScale = 0.78 + 0.22 * popP;
        const popOpacity = clamp(localT / 0.2, 0, 1);
        return (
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
              fontSize: 56,
              letterSpacing: '2px',
              textTransform: 'uppercase',
              color: scene.calloutText.color,
              textShadow: '0 4px 18px rgba(0,0,0,0.8)',
              zIndex: 75,
            }}
          >
            {scene.calloutText.text}
          </div>
        );
      })()}
    </div>
  );
};

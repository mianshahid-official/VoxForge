import React from 'react';
import { EnvironmentLayer } from '../backgrounds/EnvironmentLayer';
import { ParticlesLayer } from '../backgrounds/ParticlesLayer';
import { evalTargetTracks } from '../math';
import { StickCharacter } from '../rig/StickCharacter';
import { COLORS, FONTS, STAGE } from '../tokens';
import type { SceneSpec } from '../types';

interface TemplateProps {
  scene: SceneSpec;
  localT: number;
  hideBackground?: boolean;
}

export const WideEstablishing: React.FC<TemplateProps> = ({ scene, localT, hideBackground = false }) => {
  const cam = evalTargetTracks(scene.tracks, 'camera', localT, { scale: 1.0, x: 0, y: 0 });
  const vehicle = (scene.hudConfig?.vehicle as string) ?? (scene.povConfig?.vehicle as string) ?? '';

  return (
    <div style={{ position: 'relative', width: STAGE.width, height: STAGE.height, overflow: 'hidden' }}>
      <div
        style={{
          position: 'absolute',
          inset: 0,
          transform: `translate(${cam.x}px, ${cam.y}px) scale(${cam.scale})`,
          transformOrigin: 'center center',
        }}
      >
        {!hideBackground && <EnvironmentLayer environment={scene.environment} localT={localT} />}

        <svg
          width={STAGE.width}
          height={STAGE.height}
          viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
          style={{ position: 'absolute', inset: 0 }}
        >
          {/* Optional 2.5D Isometric / Vector Props */}
          {vehicle === 'landing_craft' && (
            <g transform={`translate(${180 + localT * 28}, ${1185 + Math.sin(localT * 3) * 4})`}>
              <polygon points="0,40 240,40 280,0 20,0" fill="#3B4559" stroke="#18202E" strokeWidth={3} />
              <polygon points="240,40 280,0 280,-35 240,5" fill="#2A3242" />
              <rect x={20} y={-28} width={220} height={28} fill="#4E5B73" />
            </g>
          )}

          {vehicle === 'czech_hedgehog' && (
            <g>
              {[260, 540, 820].map((hx) => (
                <g key={hx} transform={`translate(${hx}, 1360)`}>
                  <line x1={-48} y1={-55} x2={48} y2={55} stroke="#4C5668" strokeWidth={12} strokeLinecap="round" />
                  <line x1={48} y1={-55} x2={-48} y2={55} stroke="#363E4D" strokeWidth={12} strokeLinecap="round" />
                  <line x1={0} y1={-68} x2={0} y2={62} stroke="#5F6B80" strokeWidth={10} strokeLinecap="round" />
                </g>
              ))}
            </g>
          )}

          {vehicle === 'mars_rover' && (
            <g transform={`translate(${420 + localT * 18}, 1310)`}>
              <rect x={-70} y={-40} width={140} height={46} rx={8} fill="#D5DCE8" />
              <rect x={10} y={-85} width={14} height={48} fill="#9BA6B8" />
              <rect x={0} y={-96} width={44} height={18} rx={4} fill="#252D3D" />
              <circle cx={-12} cy={-87} r={5} fill={COLORS.hudCyan} />
              <circle cx={-50} cy={14} r={18} fill="#1A1F2B" stroke="#7A8699" strokeWidth={4} />
              <circle cx={0} cy={14} r={18} fill="#1A1F2B" stroke="#7A8699" strokeWidth={4} />
              <circle cx={50} cy={14} r={18} fill="#1A1F2B" stroke="#7A8699" strokeWidth={4} />
            </g>
          )}

          {vehicle === 'cruise_ship' && (
            <g transform={`translate(${540 - localT * 22}, 1190) scale(${Math.max(0.4, 1 - localT * 0.05)})`}>
              <polygon points="-140,20 140,20 175,-20 -115,-20" fill="#1E2B45" />
              <rect x={-95} y={-45} width={190} height={25} fill="#E6ECF5" />
              <rect x={-70} y={-68} width={130} height={23} fill="#D1DBE8" />
              <rect x={-20} y={-90} width={22} height={22} fill="#D95338" />
            </g>
          )}

          {vehicle === 'earth_telepathy' && (
            <g transform="translate(540, 1020)">
              {/* Soft cyan outer atmospheric rim glow */}
              <circle cx={0} cy={0} r={242} fill="rgba(108, 229, 255, 0.12)" />
              <circle cx={0} cy={0} r={220} fill="#123C73" stroke={COLORS.hudCyan} strokeWidth={5} />
              {/* 4 Stylized Continent Shapes */}
              <path d="M -145 -85 Q -90 -145 -25 -105 Q 10 -65 -35 -15 Q -105 5 -145 -85 Z" fill="#3C8D5E" opacity={0.9} />
              <path d="M -75 20 Q -25 5 -10 70 Q -25 145 -75 130 Q -110 75 -75 20 Z" fill="#3C8D5E" opacity={0.9} />
              <path d="M 35 -115 Q 125 -135 165 -55 Q 145 15 65 5 Q 20 -45 35 -115 Z" fill="#469969" opacity={0.9} />
              <path d="M 65 45 Q 130 35 155 100 Q 115 150 65 115 Q 45 75 65 45 Z" fill="#3C8D5E" opacity={0.9} />
              {/* 2 Translucent White Cloud Streaks */}
              <path d="M -165 -20 Q -40 -55 120 -15" fill="none" stroke="#FFFFFF" strokeWidth={14} strokeLinecap="round" opacity={0.32} />
              <path d="M -95 95 Q 30 65 165 85" fill="none" stroke="#FFFFFF" strokeWidth={11} strokeLinecap="round" opacity={0.26} />
              {[0, 1, 2].map((i) => {
                const p = (localT * 0.8 + i * 0.33) % 1;
                return (
                  <circle
                    key={i}
                    cx={0}
                    cy={0}
                    r={235 + p * 260}
                    fill="none"
                    stroke={COLORS.hudCyan}
                    strokeWidth={4}
                    opacity={0.75 * (1 - p)}
                  />
                );
              })}
            </g>
          )}

          {vehicle === 'city_chaos' &&
            [0, 1, 2, 3].map((i) => {
              const p = (localT * 1.1 + i * 0.25) % 1;
              const fade = scene.hudConfig?.fadeOut ? Math.max(0, 1 - localT / Math.max(0.5, scene.end - scene.start)) : 1;
              return (
                <circle
                  key={i}
                  cx={540}
                  cy={1020}
                  r={120 + p * 540}
                  fill="none"
                  stroke={scene.hudConfig?.fadeOut ? COLORS.hudCyan : COLORS.hudRed}
                  strokeWidth={5}
                  opacity={0.7 * (1 - p) * fade}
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
                backgroundOnly={tr.scale <= 0.55}
                wordTimings={scene.wordTimings}
              />
            );
          })}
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
            textAlign: 'center',
            fontFamily: FONTS.display,
            fontWeight: 900,
            fontSize: 54,
            letterSpacing: '2px',
            textTransform: 'uppercase',
            color: scene.calloutText.color,
            textShadow: '0 4px 18px rgba(0,0,0,0.8)',
            zIndex: 75,
          }}
        >
          {scene.calloutText.text}
        </div>
      )}
    </div>
  );
};

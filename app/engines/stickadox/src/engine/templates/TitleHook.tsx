import React from 'react';
import { EnvironmentLayer } from '../backgrounds/EnvironmentLayer';
import { ParticlesLayer } from '../backgrounds/ParticlesLayer';
import { applyEase, clamp, evalTargetTracks } from '../math';
import { StickCharacter } from '../rig/StickCharacter';
import { COLORS, FONTS, STAGE } from '../tokens';
import type { SceneSpec } from '../types';

interface TemplateProps {
  scene: SceneSpec;
  localT: number;
  hideBackground?: boolean;
}

export const TitleHook: React.FC<TemplateProps> = ({ scene, localT, hideBackground = false }) => {
  const cam = evalTargetTracks(scene.tracks, 'camera', localT, { scale: 1.0 });
  const duration = Math.max(0.1, scene.end - scene.start);
  const autoScale = scene.tracks?.some((t) => t.targetId === 'camera' && t.prop === 'scale')
    ? cam.scale
    : 1.0 + 0.06 * (localT / duration);

  const popP = applyEase(clamp(localT / 0.25, 0, 1), 'backOut');
  const titleOpacity = clamp(localT / 0.2, 0, 1);
  const titleScale = 0.78 + 0.22 * popP;

  return (
    <div style={{ position: 'relative', width: STAGE.width, height: STAGE.height, overflow: 'hidden' }}>
      <div
        style={{
          position: 'absolute',
          inset: 0,
          transform: `scale(${autoScale})`,
          transformOrigin: 'center center',
        }}
      >
        {!hideBackground && <EnvironmentLayer environment={scene.environment} localT={localT} />}

        {/* Atmospheric focal element for planet / space hooks */}
        {scene.environment === 'space_stars' && (
          <svg
            width={STAGE.width}
            height={STAGE.height}
            viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
            style={{ position: 'absolute', inset: 0 }}
          >
            <defs>
              <radialGradient id="mars-orb" cx="35%" cy="35%" r="65%">
                <stop offset="0%" stopColor="#D96B43" />
                <stop offset="60%" stopColor="#7C2614" />
                <stop offset="100%" stopColor="#1D0806" />
              </radialGradient>
            </defs>
            <circle cx={540} cy={1260} r={340} fill="url(#mars-orb)" />
            <circle
              cx={540}
              cy={1260}
              r={344}
              fill="none"
              stroke={COLORS.rimWarm}
              strokeWidth={3}
              opacity={0.45}
            />
          </svg>
        )}

        {scene.characters && scene.characters.length > 0 && (
          <svg
            width={STAGE.width}
            height={STAGE.height}
            viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
            style={{ position: 'absolute', inset: 0 }}
          >
            {scene.characters.map((ch) => (
              <StickCharacter key={ch.id} placement={ch} localT={localT} wordTimings={scene.wordTimings} />
            ))}
          </svg>
        )}
      </div>

      {!hideBackground && <ParticlesLayer mode={scene.particleMode} localT={localT} />}

      {scene.calloutText && (
        <div
          style={{
            position: 'absolute',
            left: 72,
            right: 72,
            top: scene.calloutText.y,
            transform: `translateY(-50%) scale(${titleScale})`,
            opacity: titleOpacity,
            textAlign: 'center',
            fontFamily: FONTS.display,
            fontWeight: 900,
            fontSize: 68,
            lineHeight: 1.12,
            letterSpacing: '2px',
            textTransform: 'uppercase',
            color: scene.calloutText.color || '#FFFFFF',
            textShadow: '0 0 28px rgba(255, 186, 107, 0.45), 0 6px 24px rgba(0, 0, 0, 0.85)',
            zIndex: 75,
          }}
        >
          {scene.calloutText.text}
        </div>
      )}
    </div>
  );
};

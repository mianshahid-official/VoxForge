import React from 'react';
import { EnvironmentLayer } from '../backgrounds/EnvironmentLayer';
import { ParticlesLayer } from '../backgrounds/ParticlesLayer';
import { StickCharacter } from '../rig/StickCharacter';
import { COLORS, FONTS, STAGE } from '../tokens';
import type { SceneSpec } from '../types';

interface TemplateProps {
  scene: SceneSpec;
  localT: number;
  hideBackground?: boolean;
}

export const OutroCard: React.FC<TemplateProps> = ({ scene, localT, hideBackground = false }) => {
  return (
    <div style={{ position: 'relative', width: STAGE.width, height: STAGE.height, overflow: 'hidden' }}>
      {!hideBackground && <EnvironmentLayer environment={scene.environment || 'space_stars'} localT={localT} />}
      {!hideBackground && <ParticlesLayer mode={scene.particleMode || 'stars'} localT={localT} />}

      {/* Serif Outro Question at y = 320px */}
      <div
        style={{
          position: 'absolute',
          top: 320,
          left: 80,
          right: 80,
          textAlign: 'center',
          fontFamily: FONTS.serif,
          fontWeight: 700,
          fontSize: 64,
          lineHeight: 1.2,
          color: '#FFFFFF',
          textShadow: '0 6px 24px rgba(0,0,0,0.85)',
          zIndex: 75,
        }}
      >
        {scene.calloutText?.text ? (
          scene.calloutText.text.split(/(YOU)/).map((part, idx) =>
            part === 'YOU' ? (
              <span key={idx} style={{ fontStyle: 'italic', color: COLORS.hudGold }}>
                YOU
              </span>
            ) : (
              <React.Fragment key={idx}>{part}</React.Fragment>
            )
          )
        ) : (
          <>
            What would <span style={{ fontStyle: 'italic', color: COLORS.hudGold }}>YOU</span> choose?
          </>
        )}
      </div>

      {/* Comment Speech-Bubble Pill + Red Subscribe Pill with Bell Icon */}
      <div
        style={{
          position: 'absolute',
          top: 500,
          left: 0,
          right: 0,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 28,
          zIndex: 75,
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            width: 112,
            height: 74,
            borderRadius: 999,
            background: 'rgba(255, 255, 255, 0.12)',
            border: '2.5px solid rgba(255, 255, 255, 0.3)',
          }}
        >
          <svg width="46" height="40" viewBox="0 0 46 40">
            <path
              d="M6 6 H40 A4 4 0 0 1 44 10 V28 A4 4 0 0 1 40 32 H19 L10 38 V32 H6 A4 4 0 0 1 2 28 V10 A4 4 0 0 1 6 6 Z"
              fill="none"
              stroke="#FFFFFF"
              strokeWidth="3.2"
              strokeLinejoin="round"
            />
            <circle cx="15" cy="19" r="2.6" fill="#FFFFFF" />
            <circle cx="23" cy="19" r="2.6" fill="#FFFFFF" />
            <circle cx="31" cy="19" r="2.6" fill="#FFFFFF" />
          </svg>
        </div>

        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 14,
            padding: '18px 42px',
            borderRadius: 999,
            background: COLORS.hudRed,
            color: '#FFFFFF',
            fontFamily: FONTS.display,
            fontWeight: 900,
            fontSize: 30,
            letterSpacing: '1.5px',
            boxShadow: '0 8px 28px rgba(232, 77, 61, 0.5)',
          }}
        >
          <svg width="28" height="28" viewBox="0 0 24 24" fill="#FFFFFF">
            <path d="M12 22c1.1 0 2-.9 2-2h-4a2 2 0 0 0 2 2zm6-6v-5c0-3.07-1.64-5.64-4.5-6.32V4a1.5 1.5 0 0 0-3 0v.68C7.63 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z" />
          </svg>
          <span>SUBSCRIBE</span>
        </div>
      </div>

      {/* Cast waving at bottom */}
      <svg
        width={STAGE.width}
        height={STAGE.height}
        viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
        style={{ position: 'absolute', inset: 0, zIndex: 40 }}
      >
        {(scene.characters ?? []).slice(0, 4).map((ch) => (
          <StickCharacter
            key={ch.id}
            placement={{
              ...ch,
              pose: 'wave',
              y: ch.y || 1580,
            }}
            localT={localT}
          />
        ))}
      </svg>
    </div>
  );
};

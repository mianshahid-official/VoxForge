import React from 'react';
import { EnvironmentLayer } from '../backgrounds/EnvironmentLayer';
import { ParticlesLayer } from '../backgrounds/ParticlesLayer';
import { StickCharacter } from '../rig/StickCharacter';
import { COLORS, FONTS, STAGE } from '../tokens';
import type { SceneSpec } from '../types';

interface SplitDilemmaProps {
  scene: SceneSpec;
  localT: number;
  allScenes: SceneSpec[];
  hideBackground?: boolean;
}

export const SplitDilemma: React.FC<SplitDilemmaProps> = ({ scene, localT, allScenes, hideBackground = false }) => {
  const split = scene.splitConfig;
  const topScene = allScenes.find((s) => s.id === split?.topSceneId);
  const bottomScene = allScenes.find((s) => s.id === split?.bottomSceneId);

  const countVal = scene.countdownValue ?? Math.max(1, 10 - Math.floor(localT));
  const countColor = countVal <= 3 ? COLORS.hudRed : COLORS.hudGold;

  // Optional digital timer
  const timerStart = split?.digitalTimerStart;
  const timerRemaining =
    typeof timerStart === 'number' ? Math.max(0, Math.ceil(timerStart - localT)) : null;

  return (
    <div style={{ position: 'relative', width: STAGE.width, height: STAGE.height, overflow: 'hidden' }}>
      {/* Top Half (y: 0..958) */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 0,
          width: STAGE.width,
          height: 958,
          overflow: 'hidden',
        }}
      >
        <div style={{ transform: 'translateY(-420px)' }}>
          {!hideBackground && (
            <EnvironmentLayer
              environment={topScene?.environment ?? scene.environment}
              localT={localT}
            />
          )}
          <svg width={STAGE.width} height={STAGE.height} viewBox={`0 0 ${STAGE.width} ${STAGE.height}`} style={{ position: 'absolute', inset: 0 }}>
            {(topScene?.characters ?? [
              {
                id: 'split_top_default',
                preset: 'tommy_khaki',
                x: 540,
                y: 920,
                scale: 1.4,
                facing: 'right',
                pose: 'swim',
                expression: 'terrified',
                mouthMode: 'o_gasp',
                rimColor: COLORS.rimSteel,
                rimSide: 'left',
                lifeRing: true,
              },
            ]).map((ch) => (
              <StickCharacter key={ch.id} placement={ch} localT={localT} />
            ))}
          </svg>
        </div>
        {split?.topLabel && (
          <div
            style={{
              position: 'absolute',
              top: 120,
              left: 64,
              right: 64,
              textAlign: 'center',
              fontFamily: FONTS.display,
              fontWeight: 900,
              fontSize: 48,
              color: COLORS.hudCyan,
              textShadow: '0 4px 18px rgba(0,0,0,0.9)',
            }}
          >
            {split.topLabel}
          </div>
        )}
      </div>

      {/* 4px Bright Divider */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 958,
          width: STAGE.width,
          height: 4,
          backgroundColor: '#FFFFFF',
          boxShadow: '0 0 18px rgba(255,255,255,0.8)',
          zIndex: 55,
        }}
      />

      {/* Bottom Half (y: 962..1920) */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          top: 962,
          width: STAGE.width,
          height: 958,
          overflow: 'hidden',
        }}
      >
        <div style={{ transform: 'translateY(-420px)' }}>
          {!hideBackground && (
            <EnvironmentLayer
              environment={bottomScene?.environment ?? scene.environment}
              localT={localT}
            />
          )}
          <svg width={STAGE.width} height={STAGE.height} viewBox={`0 0 ${STAGE.width} ${STAGE.height}`} style={{ position: 'absolute', inset: 0 }}>
            {(bottomScene?.characters ?? [
              {
                id: 'split_bottom_default',
                preset: 'soldier_olive',
                x: 540,
                y: 920,
                scale: 1.4,
                facing: 'left',
                pose: 'run',
                expression: 'angry',
                mouthMode: 'closed',
                rimColor: COLORS.rimWarm,
                rimSide: 'right',
              },
            ]).map((ch) => (
              <StickCharacter key={ch.id} placement={ch} localT={localT} />
            ))}
          </svg>
        </div>
        {split?.bottomLabel && (
          <div
            style={{
              position: 'absolute',
              bottom: 160,
              left: 64,
              right: 64,
              textAlign: 'center',
              fontFamily: FONTS.display,
              fontWeight: 900,
              fontSize: 48,
              color: COLORS.hudRed,
              textShadow: '0 4px 18px rgba(0,0,0,0.9)',
            }}
          >
            {split.bottomLabel}
          </div>
        )}
      </div>

      {!hideBackground && <ParticlesLayer mode={scene.particleMode} localT={localT} />}

      {/* Centered Giant Countdown Numeral */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          zIndex: 75,
          pointerEvents: 'none',
        }}
      >
        <div
          style={{
            fontFamily: FONTS.display,
            fontWeight: 900,
            fontSize: 190,
            color: countColor,
            textShadow: '0 0 36px rgba(0,0,0,0.95), 0 0 24px rgba(255, 186, 107, 0.35)',
          }}
        >
          {countVal}
        </div>
      </div>

      {/* Optional Digital Timer */}
      {timerRemaining !== null && (
        <div
          style={{
            position: 'absolute',
            top: 90,
            right: 70,
            fontFamily: FONTS.mono,
            fontWeight: 700,
            fontSize: 40,
            color: COLORS.hudRed,
            zIndex: 80,
          }}
        >
          0:0{timerRemaining}
        </div>
      )}

      {/* Optional Bottom ECG Waveform Pulse */}
      {split?.showEcg && (
        <svg
          width={STAGE.width}
          height={120}
          viewBox={`0 0 ${STAGE.width} 120`}
          style={{ position: 'absolute', bottom: 48, left: 0, zIndex: 80 }}
        >
          <path
            d={`M 0 60 L 380 60 L 420 20 L 450 100 L 485 15 L 520 95 L 555 60 L ${STAGE.width} 60`}
            fill="none"
            stroke={COLORS.hudRed}
            strokeWidth={5}
            strokeDasharray="1080"
            strokeDashoffset={-((localT * 420) % 1080)}
          />
        </svg>
      )}
    </div>
  );
};

import React from 'react';
import { EnvironmentLayer } from './backgrounds/EnvironmentLayer';
import { ParticlesLayer } from './backgrounds/ParticlesLayer';
import { Vignette } from './effects/Vignette';
import { evalShake } from './math';
import { BlueprintHud } from './templates/BlueprintHud';
import { EcuReaction } from './templates/EcuReaction';
import { OutroCard } from './templates/OutroCard';
import { PovInsert } from './templates/PovInsert';
import { SideStage } from './templates/SideStage';
import { SplitDilemma } from './templates/SplitDilemma';
import { TitleHook } from './templates/TitleHook';
import { WideEstablishing } from './templates/WideEstablishing';
import { COLORS, FONTS, STAGE } from './tokens';
import type { EpisodeSpec, SceneSpec } from './types';

export interface CompositionProps {
  episode: EpisodeSpec;
  currentTime: number;
}

export const Composition: React.FC<CompositionProps> = ({ episode, currentTime }) => {
  const clampedTime = Math.max(0, Math.min(currentTime, episode.meta.duration - 0.0001));
  const scene: SceneSpec | undefined =
    episode.scenes.find((s) => clampedTime >= s.start && clampedTime < s.end) ??
    episode.scenes[episode.scenes.length - 1];

  if (!scene) {
    return (
      <div
        style={{
          width: STAGE.width,
          height: STAGE.height,
          background: COLORS.spaceDeep,
          color: '#FFFFFF',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontFamily: FONTS.display,
          fontSize: 36,
        }}
      >
        NO SCENES
      </div>
    );
  }

  const localT = Math.max(0, clampedTime - scene.start);
  const shake = evalShake(scene.shakeAt, localT);

  const renderTemplate = () => {
    switch (scene.template) {
      case 'TitleHook':
        return <TitleHook scene={scene} localT={localT} />;
      case 'EcuReaction':
        return <EcuReaction scene={scene} localT={localT} />;
      case 'SideStage':
        return <SideStage scene={scene} localT={localT} />;
      case 'WideEstablishing':
        return <WideEstablishing scene={scene} localT={localT} />;
      case 'BlueprintHud':
        return <BlueprintHud scene={scene} localT={localT} />;
      case 'PovInsert':
        return <PovInsert scene={scene} localT={localT} />;
      case 'SplitDilemma':
        return <SplitDilemma scene={scene} localT={localT} allScenes={episode.scenes} />;
      case 'OutroCard':
        return <OutroCard scene={scene} localT={localT} />;
    }
  };

  const targetW = episode.meta.width || STAGE.width;
  const targetH = episode.meta.height || STAGE.height;
  const isNativePortrait = targetW === STAGE.width && targetH === STAGE.height;
  const coverScale = Math.max(targetW / STAGE.width, targetH / STAGE.height);
  const fitScale = Math.min(targetW / STAGE.width, targetH / STAGE.height);

  return (
    <div
      style={{
        position: 'relative',
        width: targetW,
        height: targetH,
        overflow: 'hidden',
        backgroundColor: COLORS.spaceDeep,
        userSelect: 'none',
      }}
    >
      {/* Full-bleed responsive backdrop in 16:9 / 1:1 so there are zero black bars */}
      {!isNativePortrait && (
        <div
          style={{
            position: 'absolute',
            left: (targetW - STAGE.width * coverScale) / 2,
            top: (targetH - STAGE.height * coverScale) / 2,
            width: STAGE.width,
            height: STAGE.height,
            transformOrigin: 'top left',
            transform: `scale(${coverScale})`,
            pointerEvents: 'none',
          }}
        >
          <EnvironmentLayer environment={scene.environment} localT={localT} />
          <ParticlesLayer mode={scene.particleMode} localT={localT} />
        </div>
      )}

      <div
        style={{
          position: 'absolute',
          left: isNativePortrait ? 0 : (targetW - STAGE.width * fitScale) / 2,
          top: isNativePortrait ? 0 : (targetH - STAGE.height * fitScale) / 2,
          width: STAGE.width,
          height: STAGE.height,
          transformOrigin: 'top left',
          transform: `translate(${shake.dx}px, ${shake.dy}px) scale(${isNativePortrait ? 1 : fitScale})`,
        }}
      >
        {renderTemplate()}
      </div>

      {/* Global Top-Right Time Badge */}
      {scene.timeBadge && (
        <div
          style={{
            position: 'absolute',
            top: Math.round(targetH * 0.05),
            right: Math.round(targetW * 0.05),
            fontFamily: FONTS.display,
            fontWeight: 900,
            fontSize: Math.max(24, Math.round(targetH * 0.036)),
            letterSpacing: '2px',
            textTransform: 'uppercase',
            color: COLORS.hudGold,
            textShadow: '0 4px 18px rgba(0, 0, 0, 0.85)',
            zIndex: 85,
          }}
        >
          {scene.timeBadge}
        </div>
      )}

      {/* Global Edge Vignette */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          pointerEvents: 'none',
          background: 'radial-gradient(circle at 50% 50%, rgba(0,0,0,0) 55%, rgba(0,0,0,0.52) 100%)',
          zIndex: 90,
        }}
      />
    </div>
  );
};

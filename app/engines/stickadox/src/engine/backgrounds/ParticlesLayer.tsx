import React from 'react';
import { computeDeterministicParticles } from '../math';
import { STAGE } from '../tokens';
import type { ParticleMode } from '../types';

interface ParticlesLayerProps {
  mode: ParticleMode;
  localT: number;
}

export const ParticlesLayer: React.FC<ParticlesLayerProps> = ({ mode, localT }) => {
  if (mode === 'none') return null;

  const count = mode === 'rain' ? 56 : 48;
  const particles = computeDeterministicParticles(count, STAGE.width, STAGE.height, localT, mode);

  return (
    <svg
      width={STAGE.width}
      height={STAGE.height}
      viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
      style={{
        position: 'absolute',
        inset: 0,
        pointerEvents: 'none',
        zIndex: 60,
      }}
    >
      {particles.map((p) => {
        if (mode === 'rain') {
          const dx = -p.size * 0.21255;
          const dy = p.size;
          return (
            <line
              key={p.id}
              x1={p.x}
              y1={p.y}
              x2={p.x + dx}
              y2={p.y + dy}
              stroke="#BBD4F5"
              strokeWidth={1.8}
              strokeLinecap="round"
              opacity={p.opacity}
            />
          );
        }
        if (mode === 'bubbles') {
          return (
            <circle
              key={p.id}
              cx={p.x}
              cy={p.y}
              r={p.size}
              fill="none"
              stroke="#9CE7FF"
              strokeWidth={1.6}
              opacity={p.opacity}
            />
          );
        }
        return (
          <circle
            key={p.id}
            cx={p.x}
            cy={p.y}
            r={p.size}
            fill={mode === 'stars' ? '#FFFFFF' : '#FFE3BD'}
            opacity={p.opacity}
          />
        );
      })}
    </svg>
  );
};

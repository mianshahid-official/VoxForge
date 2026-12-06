import React from 'react';
import { EnvironmentLayer } from '../backgrounds/EnvironmentLayer';
import { ParticlesLayer } from '../backgrounds/ParticlesLayer';
import { seededHash } from '../math';
import { COLORS, FONTS, STAGE } from '../tokens';
import type { PovWidgetType, SceneSpec } from '../types';

interface TemplateProps {
  scene: SceneSpec;
  localT: number;
  hideBackground?: boolean;
}

export const PovInsert: React.FC<TemplateProps> = ({ scene, localT, hideBackground = false }) => {
  const cfg = scene.povConfig ?? {};
  const povType = (cfg.type as PovWidgetType) ?? 'WristWatch';

  const renderPov = () => {
    switch (povType) {
      case 'WristWatch': {
        const topLabel = (cfg.topLabel as string) ?? 'JUNE 6, 1944';
        const subLabel = (cfg.subLabel as string) ?? '6:25 A.M.';
        const baseHour = typeof cfg.hourAngle === 'number' ? cfg.hourAngle : 192.5;
        const baseMin = typeof cfg.minuteAngle === 'number' ? cfg.minuteAngle : 150;
        const secAngle = (localT * 6) % 360;
        return (
          <g>
            <text
              x={540}
              y={340}
              textAnchor="middle"
              fill={COLORS.hudGold}
              fontFamily={FONTS.display}
              fontWeight={900}
              fontSize={64}
              letterSpacing={3}
            >
              {topLabel}
            </text>
            <text
              x={540}
              y={420}
              textAnchor="middle"
              fill="#FFFFFF"
              fontFamily={FONTS.display}
              fontWeight={700}
              fontSize={44}
              letterSpacing={2}
            >
              {subLabel}
            </text>
            {/* Wrist strap */}
            <rect x={450} y={540} width={180} height={920} rx={24} fill="#2A241E" stroke="#161310" strokeWidth={6} />
            {/* Watch bezel */}
            <circle cx={540} cy={1000} r={220} fill="#1B2029" stroke="#7A8699" strokeWidth={16} />
            <circle cx={540} cy={1000} r={192} fill="#0F131B" />
            {/* Tick marks */}
            {Array.from({ length: 12 }).map((_, i) => {
              const a = (i * 30 * Math.PI) / 180;
              return (
                <line
                  key={i}
                  x1={540 + Math.sin(a) * 155}
                  y1={1000 - Math.cos(a) * 155}
                  x2={540 + Math.sin(a) * 180}
                  y2={1000 - Math.cos(a) * 180}
                  stroke="#DDE3EE"
                  strokeWidth={i % 3 === 0 ? 6 : 3}
                />
              );
            })}
            {/* Hour hand */}
            <line
              x1={540}
              y1={1000}
              x2={540 + Math.sin((baseHour * Math.PI) / 180) * 105}
              y2={1000 - Math.cos((baseHour * Math.PI) / 180) * 105}
              stroke="#FFFFFF"
              strokeWidth={12}
              strokeLinecap="round"
            />
            {/* Minute hand */}
            <line
              x1={540}
              y1={1000}
              x2={540 + Math.sin(((baseMin + localT * 0.5) * Math.PI) / 180) * 145}
              y2={1000 - Math.cos(((baseMin + localT * 0.5) * Math.PI) / 180) * 145}
              stroke="#FFFFFF"
              strokeWidth={8}
              strokeLinecap="round"
            />
            {/* Second hand */}
            <line
              x1={540}
              y1={1000}
              x2={540 + Math.sin((secAngle * Math.PI) / 180) * 165}
              y2={1000 - Math.cos((secAngle * Math.PI) / 180) * 165}
              stroke={COLORS.hudRed}
              strokeWidth={3.5}
              strokeLinecap="round"
            />
            <circle cx={540} cy={1000} r={10} fill={COLORS.hudGold} />
          </g>
        );
      }

      case 'PhotoHold': {
        const caption = (cfg.caption as string) ?? 'HOME';
        const tilt = Math.sin(localT * 1.4) * 1.5 - 3;
        return (
          <g transform={`translate(540, 960) rotate(${tilt})`}>
            {/* Polaroid frame */}
            <rect x={-240} y={-290} width={480} height={580} rx={8} fill="#E9E2D2" />
            <rect x={-205} y={-255} width={410} height={410} fill="#7B6246" />
            {/* Sepia family silhouettes */}
            <circle cx={-55} cy={-55} r={34} fill="#3F3021" />
            <path d="M -95 90 Q -55 -10 -15 90 Z" fill="#3F3021" />
            <circle cx={55} cy={-40} r={30} fill="#4D3B29" />
            <path d="M 18 90 Q 55 0 92 90 Z" fill="#4D3B29" />
            <text
              x={0}
              y={235}
              textAnchor="middle"
              fill="#2B2219"
              fontFamily={FONTS.serif}
              fontWeight={700}
              fontSize={44}
            >
              {caption}
            </text>
          </g>
        );
      }

      case 'RifleShake': {
        const dx = Math.sin(localT * 42) * 3;
        const dy = Math.cos(localT * 37) * 3;
        return (
          <g transform={`translate(${dx}, ${dy})`}>
            {/* POV forearms */}
            <path d="M 120 1920 L 380 1240" stroke={COLORS.soldierOlive} strokeWidth={72} strokeLinecap="round" />
            <path d="M 960 1920 L 620 1280" stroke={COLORS.soldierOliveFar} strokeWidth={72} strokeLinecap="round" />
            {/* Rifle receiver & barrel */}
            <g transform="translate(540, 1180) rotate(-32)">
              <rect x={-240} y={-24} width={680} height={44} rx={8} fill="#1A1F28" />
              <rect x={-320} y={-10} width={160} height={54} rx={8} fill="#4E3824" />
              <rect x={280} y={-14} width={280} height={18} rx={4} fill="#252C38" />
            </g>
          </g>
        );
      }

      case 'CctvGrid': {
        return (
          <g transform="translate(120, 420)">
            {Array.from({ length: 9 }).map((_, i) => {
              const col = i % 3;
              const row = Math.floor(i / 3);
              const x = col * 290;
              const y = row * 230;
              return (
                <g key={i} transform={`translate(${x}, ${y})`}>
                  <rect width={260} height={195} rx={8} fill="#09131D" stroke="#253952" strokeWidth={4} />
                  <circle cx={24} cy={24} r={6} fill={i === 4 ? COLORS.hudRed : COLORS.hudGreen} />
                  <text x={40} y={30} fill="#7DA2C7" fontFamily={FONTS.mono} fontSize={18}>
                    CAM 0{i + 1}
                  </text>
                </g>
              );
            })}
            {/* Sleeping guard silhouette at bottom */}
            <circle cx={420} cy={880} r={54} fill="#101218" />
            <path d="M 280 1120 Q 420 920 560 1120 Z" fill="#232938" />
          </g>
        );
      }

      case 'TwoButtons3D': {
        const leftLabel = (cfg.leftLabel as string) ?? 'WELCOME';
        const rightLabel = (cfg.rightLabel as string) ?? 'CLOSE';
        const hoverSide = (cfg.hoverSide as string) ?? 'center';
        const handX = hoverSide === 'left' ? 310 : hoverSide === 'right' ? 770 : 540 + Math.sin(localT * 2.5) * 140;
        return (
          <g>
            {/* Left Cyan Pill */}
            <g transform="translate(290, 960)">
              <rect x={-180} y={-68} width={360} height={152} rx={76} fill="#1F6D85" />
              <rect x={-180} y={-84} width={360} height={148} rx={74} fill={COLORS.hudCyan} />
              <text
                x={0}
                y={8}
                textAnchor="middle"
                fill="#06121C"
                fontFamily={FONTS.display}
                fontWeight={900}
                fontSize={40}
              >
                {leftLabel}
              </text>
            </g>
            {/* Right Red Pill */}
            <g transform="translate(790, 960)">
              <rect x={-180} y={-68} width={360} height={152} rx={76} fill="#8A241A" />
              <rect x={-180} y={-84} width={360} height={148} rx={74} fill={COLORS.hudRed} />
              <text
                x={0}
                y={8}
                textAnchor="middle"
                fill="#FFFFFF"
                fontFamily={FONTS.display}
                fontWeight={900}
                fontSize={40}
              >
                {rightLabel}
              </text>
            </g>
            {/* Hovering silhouette hand */}
            <g transform={`translate(${handX}, ${1220 + Math.sin(localT * 3) * 12})`}>
              <path d="M -22 260 L -22 30 Q -22 -10 0 -10 Q 22 -10 22 30 L 22 260 Z" fill="#101218" stroke={COLORS.rimWarm} strokeWidth={3} />
            </g>
          </g>
        );
      }

      case 'MicroscopeSlide': {
        return (
          <g transform="translate(540, 960)">
            <circle cx={0} cy={0} r={340} fill="#0D2436" stroke="#4D7899" strokeWidth={18} />
            <circle cx={0} cy={0} r={320} fill="#133A52" />
            {Array.from({ length: 14 }).map((_, i) => {
              const bx = (seededHash(i, 20) - 0.5) * 420 + Math.sin(localT * 1.4 + i) * 35;
              const by = (seededHash(i, 21) - 0.5) * 420 + Math.cos(localT * 1.1 + i) * 35;
              const rot = seededHash(i, 22) * 180 + localT * 20;
              return (
                <ellipse
                  key={i}
                  cx={bx}
                  cy={by}
                  rx={24}
                  ry={9}
                  fill={i % 3 === 0 ? COLORS.hudGold : COLORS.hudCyan}
                  opacity={0.75}
                  transform={`rotate(${rot} ${bx} ${by})`}
                />
              );
            })}
          </g>
        );
      }
    }
  };

  return (
    <div style={{ position: 'relative', width: STAGE.width, height: STAGE.height, overflow: 'hidden' }}>
      {!hideBackground && <EnvironmentLayer environment={scene.environment} localT={localT} blur />}
      <svg
        width={STAGE.width}
        height={STAGE.height}
        viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
        style={{ position: 'absolute', inset: 0, zIndex: 30 }}
      >
        {renderPov()}
      </svg>
      {!hideBackground && <ParticlesLayer mode={scene.particleMode} localT={localT} />}
    </div>
  );
};

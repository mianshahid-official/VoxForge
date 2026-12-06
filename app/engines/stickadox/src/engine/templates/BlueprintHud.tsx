import React from 'react';
import { EnvironmentLayer } from '../backgrounds/EnvironmentLayer';
import { ParticlesLayer } from '../backgrounds/ParticlesLayer';
import { applyEase, clamp } from '../math';
import { COLORS, FONTS, STAGE } from '../tokens';
import type { HudWidgetType, SceneSpec } from '../types';

interface TemplateProps {
  scene: SceneSpec;
  localT: number;
  hideBackground?: boolean;
}

export const BlueprintHud: React.FC<TemplateProps> = ({ scene, localT, hideBackground = false }) => {
  const cfg = scene.hudConfig ?? {};
  const widgetType = ((cfg.type ?? cfg.widget) as HudWidgetType) ?? 'StatBar';
  const duration = Math.max(0.2, scene.end - scene.start);
  const progress = clamp(localT / (duration * 0.75), 0, 1);
  const eased = applyEase(progress, 'easeOut');

  const header = (cfg.header as string) ?? (cfg.title as string) ?? (cfg.label as string) ?? '';
  const subHeader = (cfg.subHeader as string) ?? '';
  const isArchival = Boolean(scene.archiveGrade);
  const inkPrimary = isArchival ? '#23170D' : COLORS.hudGold;
  const inkAccent = isArchival ? '#8C2D19' : COLORS.hudCyan;
  const inkText = isArchival ? '#23170D' : '#FFFFFF';
  const trackFill = isArchival ? 'rgba(60, 43, 28, 0.15)' : 'rgba(16, 28, 56, 0.85)';
  const trackStroke = isArchival ? '#6B5035' : 'rgba(108, 229, 255, 0.4)';

  const renderWidget = () => {
    switch (widgetType) {
      case 'StatBar': {
        const fromPct = typeof cfg.fromPct === 'number' ? cfg.fromPct : 0;
        const toPct = typeof cfg.toPct === 'number' ? cfg.toPct : 100;
        const pct = fromPct + (toPct - fromPct) * eased;
        const barColor = (cfg.barColor as string) ?? inkAccent;
        const readout = (cfg.readout as string) ?? `${Math.round(pct)}%`;
        const labelTxt = (cfg.label as string) ?? 'STATUS';
        return (
          <g transform="translate(140, 820)">
            <text
              x={0}
              y={-36}
              fill={inkPrimary}
              fontFamily={FONTS.display}
              fontWeight={900}
              fontSize={labelTxt.length > 16 ? 32 : 42}
              letterSpacing={2}
            >
              {labelTxt}
            </text>
            <text
              x={800}
              y={-36}
              textAnchor="end"
              fill={barColor}
              fontFamily={FONTS.display}
              fontWeight={900}
              fontSize={44}
            >
              {readout}
            </text>
            <rect
              x={0}
              y={0}
              width={800}
              height={64}
              rx={12}
              fill={trackFill}
              stroke={trackStroke}
              strokeWidth={3}
            />
            <rect
              x={6}
              y={6}
              width={Math.max(0, (788 * pct) / 100)}
              height={52}
              rx={8}
              fill={barColor}
            />
            {Boolean(cfg.exhaustedIcons) && (
              <g transform="translate(180, 180)">
                {[0, 1, 2].map((i) => (
                  <g key={i} transform={`translate(${i * 220}, 0)`} opacity={0.85}>
                    <circle cx={0} cy={0} r={22} fill="#4B5568" />
                    <line x1={-32} y1={42} x2={32} y2={42} stroke="#4B5568" strokeWidth={12} strokeLinecap="round" />
                    <text x={0} y={84} textAnchor="middle" fill={COLORS.hudRed} fontFamily={FONTS.display} fontWeight={800} fontSize={20}>
                      EXHAUSTED
                    </text>
                  </g>
                ))}
              </g>
            )}
          </g>
        );
      }

      case 'TrajectoryMap': {
        const fromLabel = (cfg.fromLabel as string) ?? 'ORIGIN';
        const toLabel = (cfg.toLabel as string) ?? 'TARGET';
        const crossedOut = Boolean(cfg.crossedOut);
        const dashOffset = -localT * 80;
        return (
          <g>
            {/* Path */}
            <path
              d="M 220 1240 Q 540 720 860 640"
              fill="none"
              stroke={inkAccent}
              strokeWidth={6}
              strokeDasharray="18 14"
              strokeDashoffset={dashOffset}
            />
            {/* Origin Node */}
            <circle cx={220} cy={1240} r={24} fill={inkPrimary} />
            <text
              x={220}
              y={1310}
              textAnchor="middle"
              fill={inkText}
              fontFamily={FONTS.display}
              fontWeight={800}
              fontSize={34}
            >
              {fromLabel}
            </text>
            {/* Target Node */}
            <circle
              cx={860}
              cy={640}
              r={28}
              fill={crossedOut ? COLORS.hudRed : inkAccent}
            />
            <text
              x={860}
              y={580}
              textAnchor="middle"
              fill={crossedOut ? COLORS.hudRed : inkText}
              fontFamily={FONTS.display}
              fontWeight={800}
              fontSize={34}
            >
              {toLabel}
            </text>
            {/* Optional obstacles along beach/route */}
            {Boolean(cfg.obstacles) &&
              [390, 540, 690].map((ox, i) => (
                <g key={ox} transform={`translate(${ox}, ${1060 - i * 110})`}>
                  <line x1={-24} y1={-24} x2={24} y2={24} stroke={COLORS.hudRed} strokeWidth={7} />
                  <line x1={24} y1={-24} x2={-24} y2={24} stroke={COLORS.hudRed} strokeWidth={7} />
                </g>
              ))}
            {/* Crossed Out X */}
            {crossedOut && eased > 0.55 && (
              <g transform="translate(540, 880)">
                <line x1={-90} y1={-90} x2={90} y2={90} stroke={COLORS.hudRed} strokeWidth={18} strokeLinecap="round" />
                <line x1={90} y1={-90} x2={-90} y2={90} stroke={COLORS.hudRed} strokeWidth={18} strokeLinecap="round" />
              </g>
            )}
          </g>
        );
      }

      case 'DnaHelix': {
        const rungs = 12;
        return (
          <g transform="translate(540, 500)">
            {Array.from({ length: rungs }).map((_, i) => {
              const y = i * 74;
              const phase = localT * 3.0 + i * 0.55;
              const xOff = Math.sin(phase) * 140;
              const highlight = i === Math.floor((localT * 4) % rungs);
              return (
                <g key={i}>
                  <line
                    x1={-xOff}
                    y1={y}
                    x2={xOff}
                    y2={y}
                    stroke={highlight ? COLORS.hudGold : COLORS.hudCyan}
                    strokeWidth={highlight ? 8 : 4}
                    opacity={0.8}
                  />
                  <circle cx={-xOff} cy={y} r={12} fill={COLORS.hudCyan} />
                  <circle cx={xOff} cy={y} r={12} fill={COLORS.hudGold} />
                </g>
              );
            })}
          </g>
        );
      }

      case 'TargetReticle': {
        const rot = localT * 38;
        const targetText = (cfg.targetLabel as string) ?? 'TARGET: EARTH';
        return (
          <g transform="translate(540, 960)">
            {/* Multi-continent Earth core + cyan atmospheric glow */}
            <circle cx={0} cy={0} r={182} fill="rgba(108, 229, 255, 0.14)" />
            <circle cx={0} cy={0} r={160} fill="#123C73" stroke={COLORS.hudCyan} strokeWidth={4} />
            <path d="M -105 -60 Q -65 -105 -20 -75 Q 8 -45 -25 -10 Q -75 5 -105 -60 Z" fill="#3C8D5E" opacity={0.9} />
            <path d="M -55 15 Q -18 5 -8 52 Q -18 105 -55 95 Q -80 55 -55 15 Z" fill="#3C8D5E" opacity={0.9} />
            <path d="M 25 -85 Q 90 -98 120 -40 Q 105 12 48 5 Q 15 -32 25 -85 Z" fill="#469969" opacity={0.9} />
            <path d="M 48 32 Q 95 25 112 72 Q 84 110 48 84 Q 32 55 48 32 Z" fill="#3C8D5E" opacity={0.9} />
            <path d="M -120 -15 Q -30 -40 88 -12" fill="none" stroke="#FFFFFF" strokeWidth={10} strokeLinecap="round" opacity={0.3} />
            <path d="M -68 68 Q 22 48 120 62" fill="none" stroke="#FFFFFF" strokeWidth={8} strokeLinecap="round" opacity={0.25} />
            {/* Outer rotating reticle */}
            <g transform={`rotate(${rot})`}>
              <circle cx={0} cy={0} r={240} fill="none" stroke={COLORS.hudRed} strokeWidth={5} strokeDasharray="48 24" />
              <line x1={-310} y1={0} x2={-210} y2={0} stroke={COLORS.hudRed} strokeWidth={6} />
              <line x1={210} y1={0} x2={310} y2={0} stroke={COLORS.hudRed} strokeWidth={6} />
              <line x1={0} y1={-310} x2={0} y2={-210} stroke={COLORS.hudRed} strokeWidth={6} />
              <line x1={0} y1={210} x2={0} y2={310} stroke={COLORS.hudRed} strokeWidth={6} />
            </g>
            <text
              x={0}
              y={360}
              textAnchor="middle"
              fill={COLORS.hudRed}
              fontFamily={FONTS.display}
              fontWeight={900}
              fontSize={52}
              letterSpacing={4}
            >
              {targetText}
            </text>
          </g>
        );
      }

      case 'CasualtyGrid': {
        const total = typeof cfg.total === 'number' ? cfg.total : 12;
        const crossed = Array.isArray(cfg.crossedIndices) ? (cfg.crossedIndices as number[]) : [0, 2, 5, 7, 10];
        const cols = 4;
        return (
          <g transform="translate(210, 640)">
            {Array.from({ length: total }).map((_, i) => {
              const col = i % cols;
              const row = Math.floor(i / cols);
              const cx = col * 220;
              const cy = row * 240;
              const isCrossed = crossed.includes(i) && localT > 0.25 + i * 0.08;
              return (
                <g key={i} transform={`translate(${cx}, ${cy})`}>
                  <circle cx={0} cy={-45} r={22} fill={isCrossed ? '#4B5568' : COLORS.hudCyan} />
                  <line x1={0} y1={-20} x2={0} y2={48} stroke={isCrossed ? '#4B5568' : COLORS.hudCyan} strokeWidth={12} strokeLinecap="round" />
                  <line x1={-28} y1={6} x2={28} y2={6} stroke={isCrossed ? '#4B5568' : COLORS.hudCyan} strokeWidth={10} strokeLinecap="round" />
                  <line x1={0} y1={48} x2={-20} y2={95} stroke={isCrossed ? '#4B5568' : COLORS.hudCyan} strokeWidth={10} strokeLinecap="round" />
                  <line x1={0} y1={48} x2={20} y2={95} stroke={isCrossed ? '#4B5568' : COLORS.hudCyan} strokeWidth={10} strokeLinecap="round" />
                  {isCrossed && (
                    <g>
                      <line x1={-38} y1={-60} x2={38} y2={90} stroke={COLORS.hudRed} strokeWidth={11} strokeLinecap="round" />
                      <line x1={38} y1={-60} x2={-38} y2={90} stroke={COLORS.hudRed} strokeWidth={11} strokeLinecap="round" />
                    </g>
                  )}
                </g>
              );
            })}
          </g>
        );
      }

      case 'SonarRadar': {
        const sweep = (localT * 120) % 360;
        return (
          <g transform="translate(540, 960)">
            {[110, 220, 330, 440].map((r) => (
              <circle key={r} cx={0} cy={0} r={r} fill="none" stroke="rgba(108, 229, 255, 0.3)" strokeWidth={2.5} />
            ))}
            <line x1={-440} y1={0} x2={440} y2={0} stroke="rgba(108, 229, 255, 0.18)" strokeWidth={2} />
            <line x1={0} y1={-440} x2={0} y2={440} stroke="rgba(108, 229, 255, 0.18)" strokeWidth={2} />
            {/* Sweep line */}
            <line
              x1={0}
              y1={0}
              x2={Math.cos((sweep * Math.PI) / 180) * 440}
              y2={Math.sin((sweep * Math.PI) / 180) * 440}
              stroke={COLORS.hudCyan}
              strokeWidth={4}
              opacity={0.75}
            />
            {/* YOU vs HER or Pulsing Human Dots */}
            {Boolean(cfg.humanDots) ? (
              <>
                <circle cx={0} cy={0} r={16} fill={COLORS.hudGold} />
                <text x={0} y={42} textAnchor="middle" fill={COLORS.hudGold} fontFamily={FONTS.display} fontWeight={800} fontSize={26}>
                  YOU
                </text>
                {[
                  [-180, -140],
                  [210, -190],
                  [-260, 120],
                  [170, 210],
                  [40, -290],
                  [-90, 260],
                ].map(([dx, dy], idx) => {
                  const pulse = 8 + Math.abs(Math.sin(localT * 4 + idx)) * 8;
                  return (
                    <g key={idx} transform={`translate(${dx}, ${dy})`}>
                      <circle cx={0} cy={0} r={pulse * 1.8} fill="none" stroke={COLORS.hudCyan} strokeWidth={2} opacity={0.45} />
                      <circle cx={0} cy={0} r={10} fill={COLORS.hudCyan} />
                    </g>
                  );
                })}
              </>
            ) : (
              <>
                <circle cx={-120} cy={140} r={14} fill={COLORS.hudGold} />
                <text x={-120} y={185} textAnchor="middle" fill={COLORS.hudGold} fontFamily={FONTS.display} fontWeight={800} fontSize={28}>
                  YOU
                </text>
                <circle cx={190} cy={-160} r={14} fill={COLORS.hudRed} />
                <text x={190} y={-190} textAnchor="middle" fill={COLORS.hudRed} fontFamily={FONTS.display} fontWeight={800} fontSize={28}>
                  {(cfg.targetLabel as string) ?? 'HER'}
                </text>
                <line x1={-120} y1={140} x2={190} y2={-160} stroke="#FFFFFF" strokeWidth={3} strokeDasharray="10 10" opacity={0.7} />
              </>
            )}
          </g>
        );
      }

      case 'WaveformSpike': {
        const spikeStart = 0.6;
        const amp = localT < spikeStart ? 6 : Math.min(180, (localT - spikeStart) * 240);
        const pts = Array.from({ length: 40 })
          .map((_, i) => {
            const x = 140 + i * 20;
            const y = 960 + Math.sin(i * 1.4 + localT * 18) * amp * (i > 12 ? 1 : 0.2);
            return `${x},${y.toFixed(1)}`;
          })
          .join(' ');
        return (
          <g>
            <line x1={120} y1={960} x2={960} y2={960} stroke="rgba(108,229,255,0.22)" strokeWidth={2} />
            <polyline
              points={pts}
              fill="none"
              stroke={localT < spikeStart ? COLORS.hudCyan : COLORS.hudRed}
              strokeWidth={7}
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </g>
        );
      }

      case 'SecretLocks': {
        return (
          <g transform="translate(210, 620)">
            {[0, 1, 2, 3, 4, 5].map((i) => {
              const col = i % 3;
              const row = Math.floor(i / 3);
              const x = col * 330;
              const y = row * 340;
              const unlocked = localT > 0.3 + i * 0.28;
              const strokeCol = unlocked ? COLORS.hudRed : COLORS.hudCyan;
              return (
                <g key={i} transform={`translate(${x}, ${y})`}>
                  <path
                    d={unlocked ? 'M -36 -30 V -62 A 36 36 0 0 1 36 -62 V -48' : 'M -36 -30 V -56 A 36 36 0 0 1 36 -56 V -30'}
                    fill="none"
                    stroke={strokeCol}
                    strokeWidth={12}
                    strokeLinecap="round"
                  />
                  <rect x={-52} y={-30} width={104} height={86} rx={14} fill="rgba(16,28,56,0.9)" stroke={strokeCol} strokeWidth={6} />
                  <circle cx={0} cy={12} r={10} fill={strokeCol} />
                </g>
              );
            })}
          </g>
        );
      }

      case 'CognitiveOverload': {
        return (
          <g transform="translate(540, 960)">
            {/* Central head/brain silhouette */}
            <circle cx={0} cy={0} r={140} fill="#101218" stroke={COLORS.hudRed} strokeWidth={8} />
            <path d="M -55 -20 Q 0 -75 55 -20 Q 70 40 0 55 Q -70 40 -55 -20 Z" fill="none" stroke={COLORS.hudGold} strokeWidth={5} />
            {/* Bombarding wave arrows */}
            {[0, 45, 90, 135, 180, 225, 270, 315].map((deg, idx) => {
              const rad = (deg * Math.PI) / 180;
              const dist = 340 - ((localT * 180 + idx * 35) % 160);
              const x1 = Math.cos(rad) * (dist + 70);
              const y1 = Math.sin(rad) * (dist + 70);
              const x2 = Math.cos(rad) * dist;
              const y2 = Math.sin(rad) * dist;
              return (
                <line
                  key={deg}
                  x1={x1}
                  y1={y1}
                  x2={x2}
                  y2={y2}
                  stroke={idx % 2 === 0 ? COLORS.hudRed : COLORS.hudCyan}
                  strokeWidth={8}
                  strokeLinecap="round"
                />
              );
            })}
          </g>
        );
      }
    }
  };

  const isRedPulse = Boolean(cfg.redPulse);

  return (
    <div style={{ position: 'relative', width: STAGE.width, height: STAGE.height, overflow: 'hidden' }}>
      {!hideBackground && <EnvironmentLayer environment="blueprint_grid" localT={localT} />}
      {isRedPulse && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            background: `radial-gradient(circle, rgba(232, 77, 61, ${
              0.28 + 0.14 * Math.sin(localT * 12)
            }) 0%, rgba(10, 8, 16, 0.88) 100%)`,
            zIndex: 20,
          }}
        />
      )}
      <svg
        width={STAGE.width}
        height={STAGE.height}
        viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
        style={{ position: 'absolute', inset: 0, zIndex: 25 }}
      >
        {header && (
          <text
            x={540}
            y={250}
            textAnchor="middle"
            fill={inkPrimary}
            fontFamily={FONTS.display}
            fontWeight={900}
            fontSize={52}
            letterSpacing={3}
          >
            {header}
          </text>
        )}
        {subHeader && (
          <text
            x={540}
            y={320}
            textAnchor="middle"
            fill={inkAccent}
            fontFamily={FONTS.display}
            fontWeight={700}
            fontSize={34}
            letterSpacing={2}
          >
            {subHeader}
          </text>
        )}
        {!isRedPulse && renderWidget()}
      </svg>
      {/* Optional Timed Countdown Overlay (e.g. 8 BILLION MINDS -> 10, 3, 2, 1) */}
      {(() => {
        let activeCount: number | undefined = scene.countdownValue;
        if (scene.countdownTimeline && scene.countdownTimeline.length > 0) {
          activeCount = undefined;
          for (const item of scene.countdownTimeline) {
            if (localT >= item.offset) {
              activeCount = item.value;
            }
          }
        }
        if (activeCount === undefined) return null;
        return (
          <div
            style={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              zIndex: 80,
              pointerEvents: 'none',
            }}
          >
            <div
              style={{
                fontFamily: FONTS.display,
                fontWeight: 900,
                fontSize: 210,
                color: activeCount <= 3 ? COLORS.hudRed : COLORS.hudGold,
                textShadow: '0 0 40px rgba(0,0,0,0.95)',
              }}
            >
              {activeCount}
            </div>
          </div>
        );
      })()}
      {!hideBackground && <ParticlesLayer mode={scene.particleMode} localT={localT} />}
    </div>
  );
};

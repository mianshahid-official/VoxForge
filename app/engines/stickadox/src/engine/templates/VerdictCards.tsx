import React from 'react';
import { applyEase, clamp } from '../math';
import { FONTS, STAGE } from '../tokens';
import type { SceneSpec } from '../types';

interface TemplateProps {
  scene: SceneSpec;
  localT: number;
  targetW?: number;
  targetH?: number;
}

type CardIcon = 'check' | 'x' | 'scale' | 'chart' | 'none';

export const VerdictCards: React.FC<TemplateProps> = ({
  scene,
  localT,
  targetW = STAGE.width,
  targetH = STAGE.height,
}) => {
  const cfg = scene.hudConfig ?? {};
  const header = (cfg.header as string) ?? (cfg.title as string) ?? '';
  const leftLabel = (cfg.leftLabel as string) ?? (cfg.leftTitle as string) ?? 'CLAIM';
  const rightLabel = (cfg.rightLabel as string) ?? (cfg.rightTitle as string) ?? 'REALITY';
  const leftSub = (cfg.leftSub as string) ?? '';
  const rightSub = (cfg.rightSub as string) ?? '';
  const leftIcon = ((cfg.leftIcon as CardIcon) ?? 'x');
  const rightIcon = ((cfg.rightIcon as CardIcon) ?? 'scale');

  const card1P = applyEase(clamp(localT / 0.45, 0, 1), 'backOut');
  const card2P = applyEase(clamp((localT - 0.35) / 0.45, 0, 1), 'backOut');
  const icon1P = applyEase(clamp((localT - 0.55) / 0.35, 0, 1), 'easeOut');
  const icon2P = applyEase(clamp((localT - 0.85) / 0.35, 0, 1), 'easeOut');

  const renderIcon = (kind: CardIcon, progress: number) => {
    switch (kind) {
      case 'x':
        return (
          <svg width={150} height={130} viewBox="0 0 150 130">
            <line
              x1={25} y1={20} x2={25 + 100 * progress} y2={20 + 90 * progress}
              stroke="#B91C1C" strokeWidth={14} strokeLinecap="round"
            />
            {progress > 0.35 && (
              <line
                x1={125} y1={20}
                x2={125 - 100 * clamp((progress - 0.35) / 0.65, 0, 1)}
                y2={20 + 90 * clamp((progress - 0.35) / 0.65, 0, 1)}
                stroke="#B91C1C" strokeWidth={14} strokeLinecap="round"
              />
            )}
          </svg>
        );
      case 'check':
        return (
          <svg width={150} height={130} viewBox="0 0 150 130">
            <path
              d="M 25 68 L 58 102 L 125 28"
              fill="none"
              stroke="#15803D"
              strokeWidth={14}
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeDasharray={160}
              strokeDashoffset={160 * (1 - progress)}
            />
          </svg>
        );
      case 'chart':
        return (
          <svg width={160} height={130} viewBox="0 0 160 130">
            <rect x={22} y={110 - 45 * progress} width={26} height={45 * progress} rx={4} fill="#8C2D19" />
            <rect x={66} y={110 - 75 * progress} width={26} height={75 * progress} rx={4} fill="#8C2D19" />
            <rect x={110} y={110 - 100 * progress} width={26} height={100 * progress} rx={4} fill="#1E40AF" />
            <line x1={12} y1={112} x2={148} y2={112} stroke="#3A2816" strokeWidth={4} />
          </svg>
        );
      case 'scale':
      default:
        return (
          <svg width={160} height={130} viewBox="0 0 160 130" style={{ opacity: progress }}>
            <line x1={80} y1={18} x2={80} y2={112} stroke="#2A1C0E" strokeWidth={5} />
            <line x1={52} y1={112} x2={108} y2={112} stroke="#2A1C0E" strokeWidth={6} strokeLinecap="round" />
            <line x1={26} y1={34} x2={134} y2={34} stroke="#2A1C0E" strokeWidth={5} />
            <path d="M 26 34 L 14 78 L 38 78 Z" fill="none" stroke="#2A1C0E" strokeWidth={3.5} />
            <path d="M 134 34 L 122 78 L 146 78 Z" fill="none" stroke="#2A1C0E" strokeWidth={3.5} />
          </svg>
        );
    }
  };

  return (
    <div style={{ position: 'relative', width: targetW, height: targetH, overflow: 'hidden' }}>
      {/* Warm wooden desk backdrop */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background:
            'repeating-linear-gradient(180deg, #4B3B2A 0px, #4B3B2A 44px, #433425 44px, #433425 88px)',
        }}
      />
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background: 'radial-gradient(circle at 50% 48%, rgba(0,0,0,0) 42%, rgba(12,8,5,0.68) 100%)',
        }}
      />

      {header && (
        <div
          style={{
            position: 'absolute',
            top: 42,
            left: 80,
            right: 80,
            textAlign: 'center',
            fontFamily: FONTS.display,
            fontWeight: 900,
            fontSize: 38,
            letterSpacing: 2.5,
            color: '#F3EAD3',
            textShadow: '0 4px 16px rgba(0,0,0,0.75)',
          }}
        >
          {header}
        </div>
      )}

      {/* Two tilted comparison cards */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 56,
          paddingTop: header ? 48 : 0,
        }}
      >
        {/* Left Card */}
        <div
          style={{
            width: 410,
            height: 360,
            background: 'linear-gradient(145deg, #F4ECD6 0%, #E6D7B6 100%)',
            border: '8px solid #D3AF71',
            borderRadius: 10,
            boxShadow: '0 24px 55px rgba(0,0,0,0.65)',
            transform: `translateY(${(1 - card1P) * 45}px) rotate(-1.8deg) scale(${0.9 + 0.1 * card1P})`,
            opacity: card1P,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '28px 26px',
            gap: 18,
          }}
        >
          {renderIcon(leftIcon, icon1P)}
          <div
            style={{
              fontFamily: 'Georgia, serif',
              fontWeight: 800,
              fontSize: 28,
              textAlign: 'center',
              color: '#23160A',
              lineHeight: 1.25,
            }}
          >
            {leftLabel}
          </div>
          {leftSub && (
            <div
              style={{
                fontFamily: '"Courier New", monospace',
                fontWeight: 700,
                fontSize: 16,
                textAlign: 'center',
                color: '#5C3E1E',
              }}
            >
              {leftSub}
            </div>
          )}
        </div>

        {/* Right Card */}
        <div
          style={{
            width: 410,
            height: 360,
            background: 'linear-gradient(145deg, #F4ECD6 0%, #E6D7B6 100%)',
            border: '8px solid #D3AF71',
            borderRadius: 10,
            boxShadow: '0 24px 55px rgba(0,0,0,0.65)',
            transform: `translateY(${(1 - card2P) * 45}px) rotate(1.6deg) scale(${0.9 + 0.1 * card2P})`,
            opacity: card2P,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '28px 26px',
            gap: 18,
          }}
        >
          {renderIcon(rightIcon, icon2P)}
          <div
            style={{
              fontFamily: 'Georgia, serif',
              fontWeight: 800,
              fontSize: 28,
              textAlign: 'center',
              color: '#23160A',
              lineHeight: 1.25,
            }}
          >
            {rightLabel}
          </div>
          {rightSub && (
            <div
              style={{
                fontFamily: '"Courier New", monospace',
                fontWeight: 700,
                fontSize: 16,
                textAlign: 'center',
                color: '#5C3E1E',
              }}
            >
              {rightSub}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

import React from 'react';
import { applyEase, clamp } from '../math';
import { FONTS, STAGE } from '../tokens';
import type { SceneSpec } from '../types';

interface TemplateProps {
  scene: SceneSpec;
  localT: number;
  hideBackground?: boolean;
  targetW?: number;
  targetH?: number;
}

export const CaseFileDossier: React.FC<TemplateProps> = ({
  scene,
  localT,
  targetW = STAGE.width,
  targetH = STAGE.height,
}) => {
  const cfg = scene.hudConfig ?? {};
  const fileNum = (cfg.fileNum as string) ?? (scene.timeBadge || 'FILE 01');
  const title = (cfg.header as string) ?? (cfg.title as string) ?? scene.calloutText?.text ?? 'ARCHIVAL RECORD';
  const subTitle = (cfg.subHeader as string) ?? (cfg.period as string) ?? 'HISTORICAL DOSSIER';
  const subject = (cfg.subject as string) ?? title;
  const status = (cfg.status as string) ?? 'STATUS: OPEN';
  const stamp = (cfg.stamp as string) ?? '';

  // Smooth two-beat animation: 0..0.7s folder slides & settles, 0.7..1.4s folder opens into 2-page spread
  const enterP = applyEase(clamp(localT / 0.55, 0, 1), 'easeOut');
  const openP = applyEase(clamp((localT - 0.65) / 0.65, 0, 1), 'easeInOut');
  const contentP = applyEase(clamp((localT - 1.1) / 0.6, 0, 1), 'easeOut');
  const stampP = applyEase(clamp((localT - 1.65) / 0.25, 0, 1), 'backOut');

  const deskBg = (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        background:
          'repeating-linear-gradient(180deg, #4B3B2A 0px, #4B3B2A 44px, #433425 44px, #433425 88px)',
      }}
    >
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background: 'radial-gradient(circle at 50% 48%, rgba(0,0,0,0) 42%, rgba(12,8,5,0.68) 100%)',
        }}
      />
    </div>
  );

  // Subtle ambient drift across the spread
  const spreadScale = 0.96 + 0.04 * enterP + 0.02 * clamp(localT / 5.0, 0, 1);

  return (
    <div style={{ position: 'relative', width: targetW, height: targetH, overflow: 'hidden' }}>
      {deskBg}

      <div
        style={{
          position: 'absolute',
          inset: 0,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          transform: `scale(${spreadScale})`,
          opacity: enterP,
        }}
      >
        {/* Closed Manila Cover (fades/flips away as openP -> 1) */}
        {openP < 0.98 && (
          <div
            style={{
              position: 'absolute',
              width: 680,
              height: 460,
              background: 'linear-gradient(145deg, #DFBF84 0%, #CCA666 100%)',
              borderRadius: 10,
              border: '3px solid #96743D',
              boxShadow: '0 28px 60px rgba(0,0,0,0.65)',
              transform: `scaleX(${Math.max(0.05, 1 - openP)})`,
              opacity: 1 - openP,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              padding: 40,
            }}
          >
            {/* Folder Tab */}
            <div
              style={{
                position: 'absolute',
                top: -36,
                right: 48,
                width: 170,
                height: 38,
                background: '#DFBF84',
                border: '3px solid #96743D',
                borderBottom: 'none',
                borderRadius: '10px 10px 0 0',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontFamily: '"Courier New", monospace',
                fontWeight: 800,
                fontSize: 18,
                color: '#2A1C0E',
              }}
            >
              {fileNum}
            </div>
            <div
              style={{
                fontFamily: '"Courier New", monospace',
                fontWeight: 900,
                fontSize: 30,
                textAlign: 'center',
                color: '#23160A',
                letterSpacing: 1.5,
              }}
            >
              {title}
            </div>
            <div
              style={{
                marginTop: 18,
                fontFamily: '"Courier New", monospace',
                fontWeight: 700,
                fontSize: 20,
                color: '#5C3E1E',
              }}
            >
              {subTitle}
            </div>
          </div>
        )}

        {/* Open Two-Page Spread */}
        {openP > 0.05 && (
          <div
            style={{
              position: 'relative',
              width: 960,
              height: 520,
              display: 'flex',
              gap: 8,
              opacity: openP,
              transform: `scale(${0.92 + 0.08 * openP})`,
            }}
          >
            {/* Left Page: SUMMARY */}
            <div
              style={{
                flex: 1,
                background: 'linear-gradient(145deg, #F3EAD3 0%, #E7D9B8 100%)',
                border: '10px solid #D3AF71',
                borderRight: '4px solid #B59052',
                borderRadius: '8px 0 0 8px',
                boxShadow: '0 26px 55px rgba(0,0,0,0.65)',
                padding: '38px 36px',
                display: 'flex',
                flexDirection: 'column',
              }}
            >
              <div
                style={{
                  fontFamily: '"Courier New", monospace',
                  fontWeight: 800,
                  fontSize: 20,
                  color: '#3A2816',
                  marginBottom: 28,
                  letterSpacing: 2,
                }}
              >
                SUMMARY
              </div>
              {[0, 1, 2, 3, 4, 5].map((idx) => {
                const lineP = clamp((contentP * 1.4) - idx * 0.12, 0, 1);
                const wPct = idx === 5 ? 62 : 92;
                return (
                  <div
                    key={idx}
                    style={{
                      height: 6,
                      width: `${wPct * lineP}%`,
                      background: '#8E7D65',
                      borderRadius: 3,
                      marginBottom: 26,
                      opacity: 0.78,
                    }}
                  />
                );
              })}
            </div>

            {/* Right Page: Evidence Photo + Typewriter Metadata */}
            <div
              style={{
                flex: 1,
                background: 'linear-gradient(145deg, #F3EAD3 0%, #E7D9B8 100%)',
                border: '10px solid #D3AF71',
                borderLeft: '4px solid #B59052',
                borderRadius: '0 8px 8px 0',
                boxShadow: '0 26px 55px rgba(0,0,0,0.65)',
                padding: '34px 30px',
                position: 'relative',
                display: 'flex',
                flexDirection: 'column',
              }}
            >
              {/* Folder Tab on top-right */}
              <div
                style={{
                  position: 'absolute',
                  top: -38,
                  right: 30,
                  width: 150,
                  height: 30,
                  background: '#D3AF71',
                  borderRadius: '8px 8px 0 0',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontFamily: '"Courier New", monospace',
                  fontWeight: 800,
                  fontSize: 16,
                  color: '#2A1C0E',
                }}
              >
                {fileNum}
              </div>

              <div style={{ display: 'flex', gap: 22, alignItems: 'flex-start', opacity: contentP }}>
                {/* Pinned Archival Card */}
                <div
                  style={{
                    width: 165,
                    height: 210,
                    background: '#DFD6C2',
                    border: '6px solid #FFFFFF',
                    boxShadow: '0 8px 18px rgba(0,0,0,0.28)',
                    transform: 'rotate(-2deg)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    flexShrink: 0,
                  }}
                >
                  <div
                    style={{
                      fontFamily: FONTS.display,
                      fontWeight: 900,
                      fontSize: 78,
                      color: '#8C6E48',
                      opacity: 0.75,
                    }}
                  >
                    ?
                  </div>
                </div>

                {/* Typewriter Metadata */}
                <div
                  style={{
                    fontFamily: '"Courier New", monospace',
                    fontSize: 16,
                    lineHeight: 1.6,
                    color: '#2B1D10',
                    fontWeight: 700,
                  }}
                >
                  <div style={{ color: '#A32018', fontWeight: 900, fontSize: 18, marginBottom: 8 }}>
                    {fileNum}
                  </div>
                  <div>SUBJECT: {subject.slice(0, 34)}</div>
                  <div>PERIOD: {subTitle.slice(0, 24)}</div>
                  <div style={{ marginTop: 6 }}>{status}</div>
                </div>
              </div>

              {/* Handwritten Bottom Note */}
              <div
                style={{
                  marginTop: 'auto',
                  fontFamily: 'Georgia, serif',
                  fontStyle: 'italic',
                  fontSize: 22,
                  color: '#2B4C7E',
                  opacity: contentP,
                }}
              >
                {scene.calloutText?.text || title}
              </div>

              {/* Optional Red Stamp */}
              {stamp && localT >= 1.65 && (
                <div
                  style={{
                    position: 'absolute',
                    right: 26,
                    top: 235,
                    border: '4px solid #A32018',
                    color: '#A32018',
                    padding: '6px 14px',
                    borderRadius: 6,
                    fontFamily: '"Courier New", monospace',
                    fontWeight: 900,
                    fontSize: 22,
                    letterSpacing: 3,
                    transform: `rotate(-9deg) scale(${0.8 + 0.2 * stampP})`,
                    opacity: 0.88 * stampP,
                  }}
                >
                  {stamp}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

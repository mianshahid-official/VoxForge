import React from 'react';
import { COLORS, STAGE } from '../tokens';
import type { EnvironmentPreset } from '../types';
import { seededHash } from '../math';

interface EnvironmentLayerProps {
  environment: EnvironmentPreset;
  localT: number;
  blur?: boolean;
  archiveGrade?: boolean;
}

export const EnvironmentLayer: React.FC<EnvironmentLayerProps> = ({
  environment,
  localT,
  blur = false,
  archiveGrade = false,
}) => {
  const style: React.CSSProperties = {
    position: 'absolute',
    inset: 0,
    width: STAGE.width,
    height: STAGE.height,
    filter: blur ? 'blur(18px)' : undefined,
    transform: blur ? 'scale(1.08)' : undefined,
    transformOrigin: 'center center',
    overflow: 'hidden',
  };

  const renderSvgContent = () => {
    switch (environment) {
      case 'space_stars':
        return (
          <>
            <defs>
              <linearGradient id="bg-space" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={COLORS.spaceDeep} />
                <stop offset="100%" stopColor={COLORS.spaceMid} />
              </linearGradient>
              <radialGradient id="nebula-glow" cx="72%" cy="28%" r="45%">
                <stop offset="0%" stopColor="rgba(108, 229, 255, 0.16)" />
                <stop offset="100%" stopColor="rgba(108, 229, 255, 0)" />
              </radialGradient>
            </defs>
            <rect width={STAGE.width} height={STAGE.height} fill="url(#bg-space)" />
            <rect width={STAGE.width} height={STAGE.height} fill="url(#nebula-glow)" />
          </>
        );

      case 'mars_surface':
        return (
          <>
            <defs>
              <linearGradient id="bg-mars" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={COLORS.marsSkyTop} />
                <stop offset="68%" stopColor={COLORS.marsSkyBottom} />
                <stop offset="100%" stopColor={COLORS.marsGround} />
              </linearGradient>
            </defs>
            <rect width={STAGE.width} height={STAGE.height} fill="url(#bg-mars)" />
            {/* Distant pale sun */}
            <circle cx={780} cy={420} r={42} fill="#FFBA85" opacity={0.35} />
            <circle cx={780} cy={420} r={110} fill="#FFBA85" opacity={0.08} />
            {/* Distant mesas */}
            <path
              d="M 0 1180 L 160 1120 L 290 1120 L 380 1190 L 620 1155 L 740 1095 L 910 1095 L 1080 1170 L 1080 1320 L 0 1320 Z"
              fill="#2B0E09"
            />
            {/* Foreground Martian ground */}
            <path
              d="M 0 1280 Q 320 1245 640 1285 T 1080 1270 L 1080 1920 L 0 1920 Z"
              fill={COLORS.marsGround}
            />
            <ellipse cx={260} cy={1560} rx={140} ry={28} fill="#2A0D08" opacity={0.7} />
            <ellipse cx={820} cy={1690} rx={190} ry={34} fill="#2A0D08" opacity={0.65} />
          </>
        );

      case 'mars_cavern':
        return (
          <>
            <defs>
              <linearGradient id="bg-cavern" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#09080E" />
                <stop offset="55%" stopColor="#1B1018" />
                <stop offset="100%" stopColor="#0B0D16" />
              </linearGradient>
            </defs>
            <rect width={STAGE.width} height={STAGE.height} fill="url(#bg-cavern)" />
            {/* Cavern ceiling stalactites */}
            <path
              d="M 0 0 L 1080 0 L 1080 280 L 920 190 L 820 340 L 680 160 L 520 290 L 360 150 L 210 310 L 80 180 L 0 260 Z"
              fill="#05060B"
            />
            {/* Glowing cyan crystal clusters */}
            <g opacity={0.8 + 0.15 * Math.sin(localT * 2.5)}>
              <polygon points="180,1480 210,1360 245,1480" fill={COLORS.hudCyan} opacity={0.65} />
              <polygon points="230,1490 265,1395 290,1490" fill={COLORS.hudCyan} opacity={0.45} />
              <polygon points="810,1510 850,1370 885,1510" fill={COLORS.hudCyan} opacity={0.6} />
            </g>
            {/* Cavern floor */}
            <path d="M 0 1440 Q 540 1390 1080 1450 L 1080 1920 L 0 1920 Z" fill="#130D14" />
          </>
        );

      case 'ocean_night': {
        const waveShift = Math.sin(localT * 1.4) * 24;
        return (
          <>
            <defs>
              <linearGradient id="bg-ocean-sky" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={COLORS.oceanSkyTop} />
                <stop offset="100%" stopColor={COLORS.oceanSkyBottom} />
              </linearGradient>
            </defs>
            <rect width={STAGE.width} height={1260} fill="url(#bg-ocean-sky)" />
            {/* Moon */}
            <circle cx={810} cy={310} r={54} fill="#E6EFFC" opacity={0.9} />
            <circle cx={830} cy={295} r={50} fill={COLORS.oceanSkyTop} />
            {/* Water */}
            <rect y={1200} width={STAGE.width} height={720} fill={COLORS.oceanWaterDark} />
            <path
              d={`M -60 1230 Q ${240 + waveShift} 1200 ${540 + waveShift} 1230 T ${1140 + waveShift} 1230 L 1140 1920 L -60 1920 Z`}
              fill={COLORS.oceanWaterSurface}
            />
            {/* Moon reflection */}
            <ellipse cx={810} cy={1275} rx={65} ry={10} fill="#9EC5E8" opacity={0.25} />
            <ellipse cx={810} cy={1325} rx={42} ry={7} fill="#9EC5E8" opacity={0.18} />
          </>
        );
      }

      case 'underwater_rays': {
        const rayShift = Math.sin(localT * 0.8) * 18;
        return (
          <>
            <defs>
              <linearGradient id="bg-underwater" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#0D2852" />
                <stop offset="55%" stopColor="#071633" />
                <stop offset="100%" stopColor="#030A18" />
              </linearGradient>
            </defs>
            <rect width={STAGE.width} height={STAGE.height} fill="url(#bg-underwater)" />
            {/* Volumetric light shafts */}
            <polygon
              points={`${180 + rayShift},0 ${340 + rayShift},0 ${580 + rayShift},1920 ${260 + rayShift},1920`}
              fill="#6CE5FF"
              opacity={0.08}
            />
            <polygon
              points={`${520 - rayShift},0 ${690 - rayShift},0 ${960 - rayShift},1920 ${680 - rayShift},1920`}
              fill="#6CE5FF"
              opacity={0.07}
            />
            <polygon
              points={`${820 + rayShift},0 ${920 + rayShift},0 ${1080 + rayShift},1600 ${890 + rayShift},1600`}
              fill="#6CE5FF"
              opacity={0.05}
            />
            {/* Seafloor */}
            <path d="M 0 1680 Q 340 1620 720 1690 T 1080 1660 L 1080 1920 L 0 1920 Z" fill="#030812" />
          </>
        );
      }

      case 'city_night':
        return (
          <>
            <defs>
              <linearGradient id="bg-city" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#070B1A" />
                <stop offset="70%" stopColor="#162242" />
                <stop offset="100%" stopColor="#0B1120" />
              </linearGradient>
            </defs>
            <rect width={STAGE.width} height={STAGE.height} fill="url(#bg-city)" />
            {/* Skyline silhouettes */}
            {Array.from({ length: 12 }).map((_, i) => {
              const bw = 75 + seededHash(i, 10) * 55;
              const bh = 280 + seededHash(i, 11) * 420;
              const bx = i * 92;
              const by = 1320 - bh;
              return (
                <g key={i}>
                  <rect x={bx} y={by} width={bw} height={bh + 120} fill="#090F1E" />
                  {Array.from({ length: 6 }).map((__, wy) =>
                    Array.from({ length: 3 }).map((___, wx) =>
                      seededHash(i * 20 + wy * 3 + wx, 12) > 0.45 ? (
                        <rect
                          key={`${wy}-${wx}`}
                          x={bx + 12 + wx * 20}
                          y={by + 20 + wy * 38}
                          width={10}
                          height={16}
                          fill="#FFBA6B"
                          opacity={0.45}
                        />
                      ) : null
                    )
                  )}
                </g>
              );
            })}
            <rect y={1320} width={STAGE.width} height={600} fill="#0B101D" />
          </>
        );

      case 'war_beach': {
        const surfY = 1230 + Math.sin(localT * 2.2) * 8;
        return (
          <>
            <defs>
              <linearGradient id="bg-war" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={COLORS.warSkyTop} />
                <stop offset="65%" stopColor={COLORS.warSkyBottom} />
                <stop offset="100%" stopColor="#1A202C" />
              </linearGradient>
            </defs>
            <rect width={STAGE.width} height={1260} fill="url(#bg-war)" />
            {/* Distant Normandy cliffs */}
            <path
              d="M 0 1120 L 240 1055 L 540 1075 L 840 1035 L 1080 1090 L 1080 1180 L 0 1180 Z"
              fill="#151B29"
            />
            {/* Ocean strip */}
            <rect y={1160} width={STAGE.width} height={120} fill="#101B2E" />
            {/* Wet sand beach */}
            <path
              d={`M 0 ${surfY} Q 340 ${surfY - 12} 720 ${surfY + 8} T 1080 ${surfY} L 1080 1920 L 0 1920 Z`}
              fill="#2B2C32"
            />
            {/* Foam edge */}
            <path
              d={`M 0 ${surfY} Q 340 ${surfY - 12} 720 ${surfY + 8} T 1080 ${surfY}`}
              fill="none"
              stroke="#9EC5E8"
              strokeWidth={4}
              opacity={0.4}
            />
          </>
        );
      }

      case 'control_room':
        return (
          <>
            <rect width={STAGE.width} height={STAGE.height} fill="#0B111E" />
            {/* Wall panels */}
            <rect x={40} y={80} width={1000} height={1160} fill="#101829" stroke="#1E2C47" strokeWidth={3} />
            <line x1={370} y1={80} x2={370} y2={1240} stroke="#1B2840" strokeWidth={2} />
            <line x1={710} y1={80} x2={710} y2={1240} stroke="#1B2840" strokeWidth={2} />
            {/* Desk / Console */}
            <rect y={1240} width={STAGE.width} height={680} fill="#080D17" />
            <rect x={0} y={1240} width={STAGE.width} height={12} fill="#6CE5FF" opacity={0.25} />
          </>
        );

      case 'blueprint_grid':
        if (archiveGrade) {
          return (
            <>
              <defs>
                <radialGradient id="arch-parchment" cx="50%" cy="45%" r="72%">
                  <stop offset="0%" stopColor="#F2E6CB" />
                  <stop offset="65%" stopColor="#E4D2AA" />
                  <stop offset="100%" stopColor="#CBB282" />
                </radialGradient>
                <pattern id="arch-grid" width={60} height={60} patternUnits="userSpaceOnUse">
                  <path
                    d="M 60 0 L 0 0 0 60"
                    fill="none"
                    stroke="rgba(75, 53, 30, 0.16)"
                    strokeWidth={1.25}
                  />
                </pattern>
              </defs>
              <rect width={STAGE.width} height={STAGE.height} fill="url(#arch-parchment)" />
              <rect width={STAGE.width} height={STAGE.height} fill="url(#arch-grid)" />
              <rect
                x={28}
                y={28}
                width={STAGE.width - 56}
                height={STAGE.height - 56}
                fill="none"
                stroke="rgba(75, 53, 30, 0.42)"
                strokeWidth={3}
              />
              <rect
                x={38}
                y={38}
                width={STAGE.width - 76}
                height={STAGE.height - 76}
                fill="none"
                stroke="rgba(75, 53, 30, 0.22)"
                strokeWidth={1.5}
              />
            </>
          );
        }
        return (
          <>
            <rect width={STAGE.width} height={STAGE.height} fill={COLORS.blueprintBg} />
            <defs>
              <pattern id="bp-grid" width={60} height={60} patternUnits="userSpaceOnUse">
                <path
                  d="M 60 0 L 0 0 0 60"
                  fill="none"
                  stroke={COLORS.blueprintGrid}
                  strokeWidth={1.5}
                />
              </pattern>
            </defs>
            <rect width={STAGE.width} height={STAGE.height} fill="url(#bp-grid)" />
            <rect
              x={28}
              y={28}
              width={STAGE.width - 56}
              height={STAGE.height - 56}
              fill="none"
              stroke="rgba(108, 229, 255, 0.16)"
              strokeWidth={2}
            />
          </>
        );

      case 'sunset_cemetery':
        return (
          <>
            <defs>
              <linearGradient id="bg-sunset" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={COLORS.sunsetTop} />
                <stop offset="68%" stopColor={COLORS.sunsetBottom} />
                <stop offset="100%" stopColor="#1B1926" />
              </linearGradient>
            </defs>
            <rect width={STAGE.width} height={STAGE.height} fill="url(#bg-sunset)" />
            <circle cx={540} cy={980} r={110} fill="#FFBA85" opacity={0.35} />
            <path d="M 0 1240 Q 540 1160 1080 1250 L 1080 1920 L 0 1920 Z" fill="#171620" />
            {/* Memorial crosses */}
            {[160, 320, 480, 640, 800, 940].map((cx, i) => {
              const cy = 1310 + (i % 2) * 36;
              return (
                <g key={cx} transform={`translate(${cx}, ${cy})`} opacity={0.85}>
                  <rect x={-4} y={-44} width={8} height={64} fill="#D5DCE8" />
                  <rect x={-18} y={-30} width={36} height={7} fill="#D5DCE8" />
                </g>
              );
            })}
          </>
        );

      case 'elevator':
        return (
          <>
            <defs>
              <linearGradient id="bg-elev" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#141B29" />
                <stop offset="100%" stopColor="#1E283B" />
              </linearGradient>
              <radialGradient id="elev-ceil" cx="50%" cy="10%" r="55%">
                <stop offset="0%" stopColor="rgba(255, 230, 184, 0.25)" />
                <stop offset="100%" stopColor="rgba(255, 230, 184, 0)" />
              </radialGradient>
            </defs>
            <rect width={STAGE.width} height={STAGE.height} fill="url(#bg-elev)" />
            <rect width={STAGE.width} height={STAGE.height} fill="url(#elev-ceil)" />
            {/* Side metal wall panels */}
            <rect x={0} y={0} width={140} height={1500} fill="#101622" stroke="#25324A" strokeWidth={3} />
            <rect x={940} y={0} width={140} height={1500} fill="#101622" stroke="#25324A" strokeWidth={3} />
            {/* Overhead warm light strip */}
            <rect x={220} y={130} width={640} height={24} rx={12} fill="#FFE6B8" opacity={0.8} />
            {/* Elevator doors + center seam */}
            <rect x={140} y={340} width={398} height={1160} fill="#1B2436" stroke="#2F3D59" strokeWidth={4} />
            <rect x={542} y={340} width={398} height={1160} fill="#1B2436" stroke="#2F3D59" strokeWidth={4} />
            <line x1={540} y1={340} x2={540} y2={1500} stroke="#070A10" strokeWidth={8} />
            {/* Floor indicator */}
            <rect x={450} y={220} width={180} height={68} rx={10} fill="#090D16" stroke="#3B4B6B" strokeWidth={3} />
            <text x={540} y={268} textAnchor="middle" fill={COLORS.hudGold} fontWeight={900} fontSize={36}>
              ▲ 14
            </text>
            {/* Handrail */}
            <rect x={60} y={1080} width={960} height={18} rx={9} fill="#52627F" />
            <rect y={1500} width={STAGE.width} height={420} fill="#0D121C" />
          </>
        );

      case 'classroom':
        return (
          <>
            <rect width={STAGE.width} height={1420} fill="#151D2E" />
            {/* Wall trim */}
            <rect y={1395} width={STAGE.width} height={25} fill="#253047" />
            {/* Chalkboard mounted on wall */}
            <rect x={90} y={310} width={900} height={460} rx={10} fill="#133327" stroke="#6B4F38" strokeWidth={20} />
            <text x={155} y={435} fill="rgba(255,255,255,0.34)" fontSize={34} fontWeight={700}>
              E = mc²    f(x) = Σ xᵢ
            </text>
            <line x1={155} y1={520} x2={680} y2={520} stroke="rgba(255,255,255,0.22)" strokeWidth={4} />
            <rect x={320} y={752} width={140} height={12} rx={3} fill="#D5DCE8" opacity={0.6} />
            {/* Solid Floor */}
            <rect y={1420} width={STAGE.width} height={500} fill="#0B101B" />
            {/* Wooden Desks & Chairs under students */}
            {[240, 560, 840].map((dx) => (
              <g key={dx} transform={`translate(${dx}, 1365)`}>
                <rect x={-96} y={-20} width={192} height={20} rx={4} fill="#6B4F38" />
                <rect x={-76} y={0} width={14} height={95} fill="#364259" />
                <rect x={62} y={0} width={14} height={95} fill="#364259" />
                <rect x={-48} y={35} width={96} height={14} rx={3} fill="#4B3728" />
              </g>
            ))}
          </>
        );

      case 'boardroom':
        return (
          <>
            <defs>
              <linearGradient id="bg-board" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#0C1322" />
                <stop offset="100%" stopColor="#162238" />
              </linearGradient>
            </defs>
            {/* Interior conference room wall */}
            <rect width={STAGE.width} height={1480} fill="url(#bg-board)" />
            {/* Large night city window in background */}
            <rect x={110} y={240} width={860} height={740} rx={8} fill="#070C18" stroke="#2C3C5C" strokeWidth={12} />
            <line x1={395} y1={240} x2={395} y2={980} stroke="#23324D" strokeWidth={6} />
            <line x1={685} y1={240} x2={685} y2={980} stroke="#23324D" strokeWidth={6} />
            {/* Distant skyline inside window */}
            {[140, 240, 350, 470, 610, 750, 860].map((bx, i) => (
              <rect
                key={bx}
                x={bx}
                y={720 - (i % 3) * 70}
                width={75}
                height={260 + (i % 3) * 70}
                fill="#0D162B"
              />
            ))}
            {/* Chairs behind table */}
            {[280, 540, 800].map((cx) => (
              <rect key={cx} x={cx - 48} y={1240} width={96} height={130} rx={16} fill="#141B2B" stroke="#26334D" strokeWidth={3} />
            ))}
            {/* Long conference table */}
            <polygon points="70,1360 1010,1360 1080,1540 0,1540" fill="#232D42" stroke="#3A4B6E" strokeWidth={4} />
            <rect y={1540} width={STAGE.width} height={380} fill="#090D17" />
          </>
        );

      case 'living_room_dark':
        return (
          <>
            {/* Interior wall */}
            <rect width={STAGE.width} height={1450} fill="#0F1422" />
            <rect y={1430} width={STAGE.width} height={20} fill="#1C253B" />
            {/* Window with moonlight cone */}
            <rect x={680} y={240} width={280} height={460} fill="#101B34" stroke="#223152" strokeWidth={12} />
            <polygon points="680,700 960,700 1080,1580 420,1580" fill="rgba(108, 229, 255, 0.06)" />
            {/* Floor lamp silhouette + warm dim cone */}
            <line x1={180} y1={820} x2={180} y2={1450} stroke="#263147" strokeWidth={10} />
            <polygon points="130,820 230,820 250,760 110,760" fill="#2B364E" />
            <polygon points="110,820 250,820 340,1450 20,1450" fill="rgba(255, 186, 107, 0.05)" />
            {/* Sofa / Couch under sitting family */}
            <rect x={220} y={1180} width={640} height={140} rx={24} fill="#1A2236" stroke="#283552" strokeWidth={4} />
            <rect x={190} y={1250} width={70} height={200} rx={16} fill="#151C2C" />
            <rect x={820} y={1250} width={70} height={200} rx={16} fill="#151C2C" />
            <rect x={240} y={1310} width={600} height={140} rx={12} fill="#1F2940" />
            {/* Floor */}
            <rect y={1450} width={STAGE.width} height={470} fill="#070A12" />
          </>
        );

      case 'cafe_abandoned':
        return (
          <>
            <rect width={STAGE.width} height={1450} fill="#0D121F" />
            {/* Dark cafe storefront window & striped awning */}
            <rect x={110} y={420} width={860} height={820} rx={10} fill="#080B14" stroke="#222E47" strokeWidth={8} />
            {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
              <rect
                key={i}
                x={90 + i * 112}
                y={360}
                width={112}
                height={76}
                fill={i % 2 === 0 ? '#6E2B26' : '#1E273B'}
              />
            ))}
            {/* Unlit hanging pendant lamps */}
            <line x1={320} y1={436} x2={320} y2={620} stroke="#2B364E" strokeWidth={4} />
            <polygon points="280,660 360,660 340,620 300,620" fill="#232D42" />
            <line x1={760} y1={436} x2={760} y2={620} stroke="#2B364E" strokeWidth={4} />
            <polygon points="720,660 800,660 780,620 740,620" fill="#232D42" />
            {/* Glowing red CLOSED sign */}
            <rect x={420} y={700} width={240} height={74} rx={10} fill="#180A0C" stroke={COLORS.hudRed} strokeWidth={4} />
            <text x={540} y={750} textAnchor="middle" fill={COLORS.hudRed} fontWeight={900} fontSize={36} letterSpacing={3}>
              CLOSED
            </text>
            {/* Empty cafe table & 2 chairs */}
            <rect x={440} y={1240} width={200} height={16} rx={4} fill="#2B354B" />
            <rect x={532} y={1256} width={16} height={194} fill="#1E273B" />
            <rect y={1450} width={STAGE.width} height={470} fill="#070A12" />
          </>
        );

      case 'home_table':
        return (
          <>
            {/* Moody kitchen/dining room wall */}
            <rect width={STAGE.width} height={1450} fill="#121726" />
            {/* Framed wall art */}
            <rect x={160} y={480} width={150} height={190} rx={4} fill="#1B2438" stroke="#364463" strokeWidth={6} />
            <rect x={770} y={520} width={140} height={140} rx={4} fill="#1B2438" stroke="#364463" strokeWidth={6} />
            {/* Warm pendant lamp + soft downward light cone */}
            <line x1={540} y1={0} x2={540} y2={420} stroke="#2E3B56" strokeWidth={6} />
            <polygon points="460,490 620,490 580,420 500,420" fill="#3B4968" />
            <polygon points="460,490 620,490 920,1450 160,1450" fill="rgba(255, 198, 130, 0.08)" />
            {/* Dining table & 2 chairs */}
            <rect x={300} y={1240} width={480} height={20} rx={6} fill="#46372C" />
            <rect x={340} y={1260} width={16} height={190} fill="#2B221B" />
            <rect x={724} y={1260} width={16} height={190} fill="#2B221B" />
            <rect y={1450} width={STAGE.width} height={470} fill="#080B14" />
          </>
        );

      case 'office_desk':
        return (
          <>
            <rect width={STAGE.width} height={1450} fill="#0E1422" />
            {/* Harsh overhead fluorescent light cone */}
            <rect x={300} y={140} width={480} height={20} rx={10} fill="#D5E8FF" opacity={0.75} />
            <polygon points="300,160 780,160 960,1450 120,1450" fill="rgba(108, 229, 255, 0.05)" />
            {/* Office desk */}
            <rect x={220} y={1260} width={640} height={22} rx={6} fill="#253047" />
            <rect x={250} y={1282} width={18} height={168} fill="#182030" />
            <rect x={812} y={1282} width={18} height={168} fill="#182030" />
            {/* Glowing laptop/monitor on desk */}
            <rect x={440} y={1145} width={200} height={115} rx={8} fill="#091322" stroke="#6CE5FF" strokeWidth={4} />
            <line x1={460} y1={1175} x2={620} y2={1175} stroke="#E84D3D" strokeWidth={5} />
            <line x1={460} y1={1200} x2={590} y2={1200} stroke="#6CE5FF" strokeWidth={4} />
            <line x1={460} y1={1225} x2={610} y2={1225} stroke="#E84D3D" strokeWidth={4} />
            <rect y={1450} width={STAGE.width} height={470} fill="#070A12" />
          </>
        );
    }
  };

  return (
    <div style={style}>
      <svg width={STAGE.width} height={STAGE.height} viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}>
        {renderSvgContent()}
      </svg>
    </div>
  );
};

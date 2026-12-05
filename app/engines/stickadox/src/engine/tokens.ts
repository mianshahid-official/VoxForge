export const COLORS = {
  // Backgrounds & Skies
  spaceDeep: '#060A15',
  spaceMid: '#101B38',
  oceanSkyTop: '#070E22',
  oceanSkyBottom: '#122244',
  oceanWaterDark: '#060F24',
  oceanWaterSurface: '#0D1F3F',
  marsSkyTop: '#240C09',
  marsSkyBottom: '#592014',
  marsGround: '#3B150E',
  blueprintBg: '#081226',
  blueprintGrid: 'rgba(120, 195, 255, 0.07)',
  warSkyTop: '#101524',
  warSkyBottom: '#262F42',
  sunsetTop: '#291D33',
  sunsetBottom: '#D98A4E',

  // Character Bodies & Outfits
  charHeadFill: '#101218',
  charEyeWhite: '#FFFFFF',
  protagonistHoodie: '#D96B43',
  protagonistHoodieFar: '#8F3E21',
  scientistCoat: '#E6E9EF',
  scientistCoatFar: '#B4BAC7',
  soldierOlive: '#6E7F46',
  soldierOliveFar: '#47532B',
  soldierKhaki: '#B59B5C',
  soldierKhakiFar: '#7B683A',
  engineerBlue: '#5A7D9A',
  engineerBlueFar: '#395268',
  womanYellow: '#C9B448',
  womanYellowFar: '#87782B',
  alienBody: '#0D131D',
  alienGlow: '#6CE5FF',

  // Rim Lights & Accents
  rimCyan: '#6CE5FF',
  rimWarm: '#FFBA85',
  rimSteel: '#9EC5E8',
  hudGold: '#FFBA6B',
  hudCyan: '#6CE5FF',
  hudRed: '#E84D3D',
  hudGreen: '#59B35A',
} as const;

export const FONTS = {
  display: "'Montserrat', 'Arial Black', sans-serif",
  serif: "'Playfair Display', Georgia, serif",
  mono: "'JetBrains Mono', 'Consolas', monospace",
} as const;

export const STAGE = {
  width: 1080,
  height: 1920,
} as const;

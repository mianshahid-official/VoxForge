import type { EaseType, KeyframeTrack } from './types';

export function clamp(val: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, val));
}

export function lerp(a: number, b: number, t: number): number {
  const ct = clamp(t, 0, 1);
  return a + (b - a) * ct;
}

export function applyEase(t: number, ease: EaseType = 'linear'): number {
  const x = clamp(t, 0, 1);
  switch (ease) {
    case 'linear':
      return x;
    case 'easeIn':
      return x * x * x;
    case 'easeOut':
      return 1 - Math.pow(1 - x, 3);
    case 'easeInOut':
      return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
    case 'backOut': {
      const c1 = 1.70158;
      const c3 = c1 + 1;
      return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
    }
    default:
      return x;
  }
}

export function evalTrack(track: KeyframeTrack, localT: number): number {
  const span = Math.max(0.0001, track.endOffset - track.startOffset);
  const raw = clamp((localT - track.startOffset) / span, 0, 1);
  const eased = applyEase(raw, track.ease ?? 'linear');
  return track.from + (track.to - track.from) * eased;
}

export function evalTargetTracks(
  tracks: KeyframeTrack[] | undefined,
  targetId: string,
  localT: number,
  defaults: Partial<Record<KeyframeTrack['prop'], number>> = {}
): Record<KeyframeTrack['prop'], number> {
  const result: Record<KeyframeTrack['prop'], number> = {
    x: defaults.x ?? 0,
    y: defaults.y ?? 0,
    scale: defaults.scale ?? 1,
    rotation: defaults.rotation ?? 0,
    opacity: defaults.opacity ?? 1,
  };
  if (!tracks) return result;
  for (const track of tracks) {
    if (track.targetId === targetId) {
      result[track.prop] = evalTrack(track, localT);
    }
  }
  return result;
}

/**
 * Returns { dx, dy } for a 0.45s decaying shake after an explosion timestamp.
 */
export function evalShake(shakeOffsets: number[] = [], localT: number): { dx: number; dy: number } {
  for (const s of shakeOffsets) {
    const dt = localT - s;
    if (dt >= 0 && dt < 0.45) {
      const decay = 1 - dt / 0.45;
      return {
        dx: Math.sin(dt * 95) * 18 * decay,
        dy: Math.cos(dt * 110) * 14 * decay,
      };
    }
  }
  return { dx: 0, dy: 0 };
}

/**
 * Pure deterministic hash in [0, 1) from integer index & salt.
 */
export function seededHash(index: number, salt = 0): number {
  const n = Math.sin((index + 1) * 12.9898 + salt * 78.233) * 43758.5453123;
  return n - Math.floor(n);
}

export interface DeterministicParticle {
  id: number;
  x: number;
  y: number;
  size: number;
  opacity: number;
  speed: number;
}

/**
 * Generates deterministic particle positions at localT without any runtime randomness.
 */
export function computeDeterministicParticles(
  count: number,
  width: number,
  height: number,
  localT: number,
  mode: 'stars' | 'dust' | 'bubbles' | 'rain'
): DeterministicParticle[] {
  const items: DeterministicParticle[] = [];
  for (let i = 0; i < count; i++) {
    const h1 = seededHash(i, 1);
    const h2 = seededHash(i, 2);
    const h3 = seededHash(i, 3);
    const h4 = seededHash(i, 4);

    if (mode === 'stars') {
      const opacity = 0.2 + 0.65 * Math.abs(Math.sin(localT * (1.2 + h3 * 2.0) + i * 1.7));
      items.push({
        id: i,
        x: h1 * width,
        y: h2 * (height * 0.78),
        size: 1.5 + h4 * 3.0,
        opacity,
        speed: 0,
      });
    } else if (mode === 'dust') {
      const speedY = 18 + h3 * 36;
      const driftX = Math.sin(localT * 0.8 + i) * 14;
      const x = ((h1 * width + driftX) % width + width) % width;
      const y = ((h2 * height - localT * speedY) % height + height) % height;
      items.push({
        id: i,
        x,
        y,
        size: 2 + h4 * 4.5,
        opacity: 0.18 + h3 * 0.35,
        speed: speedY,
      });
    } else if (mode === 'bubbles') {
      const speedY = 75 + h3 * 130;
      const wobble = Math.sin(localT * 3.0 + i * 2.1) * 10;
      const x = ((h1 * width + wobble) % width + width) % width;
      const y = ((h2 * height - localT * speedY) % height + height) % height;
      items.push({
        id: i,
        x,
        y,
        size: 4 + h4 * 12,
        opacity: 0.22 + h3 * 0.45,
        speed: speedY,
      });
    } else {
      // rain: diagonal 12deg streaks at fixed velocity
      const speedY = 950 + h3 * 550;
      const tan12 = 0.21255; // tan(12 deg)
      const dy = localT * speedY;
      const dx = dy * tan12;
      const x = ((h1 * width - dx) % width + width) % width;
      const y = ((h2 * height + dy) % height + height) % height;
      items.push({
        id: i,
        x,
        y,
        size: 26 + h4 * 34,
        opacity: 0.16 + h3 * 0.28,
        speed: speedY,
      });
    }
  }
  return items;
}

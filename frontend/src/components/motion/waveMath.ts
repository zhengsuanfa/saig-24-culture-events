/**
 * Shared wave maths for the hero sound-wave visual.
 *
 * The WebGL scene evaluates the same functions in GLSL (see soundWaveScene.ts — keep the two in
 * sync); the static fallback (no WebGL / reduced motion) evaluates them once in JS, so both modes
 * draw the same picture: a recorder-style level meter plus a gently twisting tape ribbon.
 */

/** Layout in CSS pixels. */
export const WAVE = {
  barW: 3,
  pitch: 7,
  /** Bars rise from the band's bottom edge up to this share of the band height. */
  maxH: 0.78,
  minH: 3,
  /** Ribbon centre line (share of band height from the bottom) and amplitude. */
  ribbonY: 0.46,
  ribbonAmp: 0.17,
  ribbonHalf: 2.8,
  /** Share of bar height (from the top) tinted with the apricot "peak" colour. */
  peak: 0.82,
} as const;

/** Time (seconds) used for the frozen frame of the static fallback. */
export const STATIC_T = 7.3;

const TAU = Math.PI * 2;

/** 0..1 level of bar `i` at time `t` — a slow, speech-like envelope travelling right to left. */
export function barLevel(i: number, t: number): number {
  const x = i * 0.21;
  const a = Math.sin(x * 1.3 - t * 1.1) * 0.5 + 0.5;
  const b = Math.sin(x * 0.47 + t * 0.63 + 1.7) * 0.5 + 0.5;
  const c = Math.sin(x * 2.9 - t * 2.3 + 0.4) * 0.5 + 0.5;
  const env = 0.32 + 0.68 * (Math.sin(x * 0.19 - t * 0.42) * 0.5 + 0.5);
  return Math.min(1, Math.max(0, (a * 0.45 + b * 0.35 + c * 0.2) * env * 1.3));
}

/** Ribbon centre offset (−1..1, multiply by amplitude) at position u∈[0,1]. */
export function ribbonOffset(u: number, t: number): number {
  const k = TAU * u;
  return Math.sin(k * 1.6 - t * 0.9) * 0.8 + Math.sin(k * 3.7 + t * 1.3) * 0.2;
}

/** Ribbon twist (−1..1): ±1 = facing the viewer, 0 = edge-on. */
export function ribbonTwist(u: number, t: number): number {
  return Math.sin(TAU * u * 1.1 - t * 0.7 + 0.8);
}

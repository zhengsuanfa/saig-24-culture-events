import { useEffect, useRef, useState } from 'react';
import { useReducedMotion } from './motionPrefs';
import type { MotionProbe, SoundWaveHandle, ThreeParts } from './soundWaveScene';
import { barLevel, ribbonOffset, ribbonTwist, STATIC_T, WAVE } from './waveMath';
import '../../styles/motion.css';

type Live = { ok: boolean; reason: 'pending' | 'no-webgl' | 'load-error' | 'context-lost' | 'ready' };

/**
 * Context attributes for the visual. `failIfMajorPerformanceCaveat` keeps software-rendered
 * WebGL (no GPU) on the static fallback — this is a business tool, the animation is optional.
 */
const GL_ATTRS: WebGLContextAttributes = {
  alpha: true,
  antialias: true,
  depth: false,
  stencil: false,
  premultipliedAlpha: true,
  preserveDrawingBuffer: false,
  powerPreference: 'low-power',
  failIfMajorPerformanceCaveat: true,
};

function acquireGL(canvas: HTMLCanvasElement): WebGL2RenderingContext | null {
  try {
    return (canvas.getContext('webgl2', GL_ATTRS) as WebGL2RenderingContext | null) ?? null;
  } catch {
    return null;
  }
}

function releaseGL(gl: WebGL2RenderingContext) {
  try {
    if (!gl.isContextLost()) gl.getExtension('WEBGL_lose_context')?.loseContext();
  } catch {
    /* already gone */
  }
}

/** Run `fn` when the main thread is idle so the visual never competes with first paint. */
function whenIdle(fn: () => void): () => void {
  const w = window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number; cancelIdleCallback?: (id: number) => void };
  if (w.requestIdleCallback && w.cancelIdleCallback) {
    const id = w.requestIdleCallback(fn, { timeout: 800 });
    return () => w.cancelIdleCallback!(id);
  }
  const id = window.setTimeout(fn, 120);
  return () => window.clearTimeout(id);
}

/**
 * Decorative "living sound-wave" for the operator hero: a recorder-style level meter and a
 * twisting tape ribbon, drawn with three.js (lazy chunk) and falling back to a static SVG frame.
 *
 * - `data-motion="webgl"`: live canvas (wrapper of the canvas has data-testid="motion-canvas").
 * - `data-motion="static"`: no WebGL / load failed / context lost → static SVG (data-testid="motion-fallback").
 * - `data-motion="reduced"`: prefers-reduced-motion → static SVG, three.js is never loaded, no rAF.
 * The render loop pauses when the tab is hidden or the visual is off-screen, and everything is
 * disposed on unmount (renderer, geometries, materials, listeners, WebGL context).
 */
export function SoundWaveMotion({ className = '' }: { className?: string }) {
  const reduced = useReducedMotion();
  const wrapRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const [live, setLive] = useState<Live>({ ok: false, reason: 'pending' });

  useEffect(() => {
    const wrap = wrapRef.current;
    const stage = stageRef.current;
    if (reduced || !wrap || !stage) return;
    let disposed = false;
    let handle: SoundWaveHandle | null = null;
    let cancelIdle: (() => void) | null = null;

    const boot = () => {
      const canvas = document.createElement('canvas');
      canvas.className = 'motion-wave__canvas';
      canvas.setAttribute('aria-hidden', 'true');
      const gl = acquireGL(canvas);
      if (!gl) {
        setLive({ ok: false, reason: 'no-webgl' });
        return;
      }
      import('three')
        .then(({ WebGLRenderer, Scene, OrthographicCamera, BufferGeometry, BufferAttribute, ShaderMaterial, Mesh }) => {
          const parts: ThreeParts = { WebGLRenderer, Scene, OrthographicCamera, BufferGeometry, BufferAttribute, ShaderMaterial, Mesh };
          return import('./soundWaveScene').then(({ startSoundWave }) => ({ parts, startSoundWave }));
        })
        .then(({ parts, startSoundWave }) => {
          if (disposed) {
            releaseGL(gl);
            return;
          }
          stage.appendChild(canvas);
          handle = startSoundWave({
            parts,
            canvas,
            gl,
            wrap: wrap as MotionProbe,
            stage,
            onContextLost: () => {
              handle?.dispose();
              handle = null;
              if (!disposed) setLive({ ok: false, reason: 'context-lost' });
            },
          });
          setLive({ ok: true, reason: 'ready' });
        })
        .catch(() => {
          canvas.remove();
          handle?.dispose();
          handle = null;
          releaseGL(gl);
          if (!disposed) setLive({ ok: false, reason: 'load-error' });
        });
    };

    // Start lazily: only once the hero is actually on screen, and when the main thread is idle.
    const io = new IntersectionObserver((entries) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      io.disconnect();
      cancelIdle = whenIdle(boot);
    });
    io.observe(wrap);

    return () => {
      disposed = true;
      io.disconnect();
      cancelIdle?.();
      handle?.dispose();
      handle = null;
      setLive({ ok: false, reason: 'pending' });
    };
  }, [reduced]);

  const mode = reduced ? 'reduced' : live.ok ? 'webgl' : 'static';
  return (
    <div ref={wrapRef} className={`motion-wave ${className}`} data-motion={mode} data-motion-reason={reduced ? 'reduced' : live.reason} aria-hidden="true">
      {mode !== 'webgl' ? <StaticWave /> : null}
      <div ref={stageRef} className="motion-wave__stage" data-testid={mode === 'webgl' ? 'motion-canvas' : undefined} />
    </div>
  );
}

const VB_W = 640;
const VB_H = 72;

/** Frozen frame of the same wave (same maths as the shaders, at t = STATIC_T). */
function StaticWave() {
  const count = Math.floor(VB_W / WAVE.pitch);
  const x0 = VB_W - count * WAVE.pitch + (WAVE.pitch - WAVE.barW) / 2;
  const maxH = VB_H * WAVE.maxH;
  const bars: string[] = [];
  const peaks: string[] = [];
  for (let i = 0; i < count; i++) {
    const h = WAVE.minH + (maxH - WAVE.minH) * barLevel(i, STATIC_T);
    const x = (x0 + i * WAVE.pitch).toFixed(1);
    const peakFrom = maxH * WAVE.peak;
    const body = Math.min(h, peakFrom);
    bars.push(`M${x} ${VB_H}v${(-body).toFixed(1)}h${WAVE.barW}v${body.toFixed(1)}z`);
    if (h > peakFrom) peaks.push(`M${x} ${(VB_H - peakFrom).toFixed(1)}v${(peakFrom - h).toFixed(1)}h${WAVE.barW}v${(h - peakFrom).toFixed(1)}z`);
  }
  const top: string[] = [];
  const bottom: string[] = [];
  const N = 96;
  for (let s = 0; s <= N; s++) {
    const u = s / N;
    const y = VB_H - (WAVE.ribbonY * VB_H + WAVE.ribbonAmp * VB_H * ribbonOffset(u, STATIC_T));
    const hw = WAVE.ribbonHalf * (0.28 + 0.72 * Math.abs(ribbonTwist(u, STATIC_T)));
    top.push(`${(u * VB_W).toFixed(1)} ${(y - hw).toFixed(1)}`);
    bottom.unshift(`${(u * VB_W).toFixed(1)} ${(y + hw).toFixed(1)}`);
  }
  return (
    <svg className="motion-wave__static" data-testid="motion-fallback" viewBox={`0 0 ${VB_W} ${VB_H}`} preserveAspectRatio="xMaxYMax slice" focusable="false" aria-hidden="true">
      <path d={bars.join('')} fill="#127a68" opacity="0.5" />
      <path d={peaks.join('')} fill="#e8692c" opacity="0.6" />
      <path d={`M${top.join('L')}L${bottom.join('L')}Z`} fill="#e8692c" opacity="0.85" />
    </svg>
  );
}

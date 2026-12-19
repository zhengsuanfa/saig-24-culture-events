/**
 * three.js scene + run loop for the hero sound-wave visual.
 *
 * This module never imports three.js at runtime: the component loads it with a dynamic
 * `import('three')` and passes the constructors in, so three.js and this file both live in lazy
 * chunks and the main bundle does not grow. Only `import type` is used here.
 *
 * Scene: 2 meshes / 2 draw calls, all animation is done in vertex shaders from one `uTime`
 * uniform (no per-frame geometry uploads), orthographic camera in CSS pixels.
 */
import type { BufferAttribute, BufferGeometry, Mesh, OrthographicCamera, Scene, ShaderMaterial, WebGLRenderer } from 'three';
import { STATIC_T, WAVE } from './waveMath';

export type ThreeParts = {
  WebGLRenderer: typeof WebGLRenderer;
  Scene: typeof Scene;
  OrthographicCamera: typeof OrthographicCamera;
  BufferGeometry: typeof BufferGeometry;
  BufferAttribute: typeof BufferAttribute;
  ShaderMaterial: typeof ShaderMaterial;
  Mesh: typeof Mesh;
};

export type MotionState = 'running' | 'paused';

/** Expando fields on the wrapper element, read by e2e tests (no DOM writes per frame). */
export type MotionProbe = HTMLElement & { motionFrames?: number; motionCpuMs?: number; motionDrawCalls?: number };

export type SoundWaveOptions = {
  parts: ThreeParts;
  canvas: HTMLCanvasElement;
  gl: WebGL2RenderingContext;
  /** Element observed for visibility (pause when off-screen) and used as the test probe. */
  wrap: MotionProbe;
  /** Element whose size the canvas follows. */
  stage: HTMLElement;
  /** Called if the browser drops the WebGL context (GPU reset, too many contexts…). */
  onContextLost: () => void;
};

export type SoundWaveHandle = { dispose: () => void };

const MAX_BARS = 240;
const RIBBON_SEGMENTS = 160;
const MAX_DPR = 2;

/** sRGB brand colours passed straight to the shaders (no colour-management conversion). */
function rgb(hex: number): [number, number, number] {
  return [((hex >> 16) & 255) / 255, ((hex >> 8) & 255) / 255, (hex & 255) / 255];
}

const BAR_VERT = /* glsl */ `
uniform float uTime;
uniform float uCount;
uniform float uPitch;
uniform float uBarW;
uniform float uMaxH;
uniform float uMinH;
uniform float uX0;
varying float vPx;
float level(float i, float t) {
  float x = i * 0.21;
  float a = sin(x * 1.3 - t * 1.1) * 0.5 + 0.5;
  float b = sin(x * 0.47 + t * 0.63 + 1.7) * 0.5 + 0.5;
  float c = sin(x * 2.9 - t * 2.3 + 0.4) * 0.5 + 0.5;
  float env = 0.32 + 0.68 * (sin(x * 0.19 - t * 0.42) * 0.5 + 0.5);
  return clamp((a * 0.45 + b * 0.35 + c * 0.2) * env * 1.3, 0.0, 1.0);
}
void main() {
  float i = position.z;
  float on = 1.0 - step(uCount - 0.5, i);
  float h = mix(uMinH, uMaxH, level(i, uTime)) * on;
  vec2 p = vec2(uX0 + i * uPitch + position.x * uBarW * on, position.y * h);
  vPx = p.y;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 0.0, 1.0);
}
`;

const BAR_FRAG = /* glsl */ `
uniform vec3 uLow;
uniform vec3 uHigh;
uniform vec3 uPeak;
uniform float uMaxH;
uniform float uPeakAt;
uniform float uOpacity;
varying float vPx;
void main() {
  float rel = vPx / uMaxH;
  vec3 col = mix(uLow, uHigh, smoothstep(0.0, 0.75, rel));
  col = mix(col, uPeak, smoothstep(uPeakAt - 0.02, uPeakAt + 0.02, rel));
  gl_FragColor = vec4(col, uOpacity);
}
`;

const RIBBON_VERT = /* glsl */ `
uniform float uTime;
uniform float uWidth;
uniform float uHeight;
uniform float uCenter;
uniform float uAmp;
uniform float uHalf;
varying float vDist;
varying float vHalf;
varying float vFace;
const float TAU = 6.28318530718;
float offs(float u, float t) {
  float k = TAU * u;
  return sin(k * 1.6 - t * 0.9) * 0.8 + sin(k * 3.7 + t * 1.3) * 0.2;
}
void main() {
  float u = position.x;
  float side = position.y;
  float amp = uAmp * uHeight;
  float y = uCenter * uHeight + amp * offs(u, uTime);
  float e = 0.002;
  float dy = amp * (offs(u + e, uTime) - offs(u - e, uTime)) / (2.0 * e * max(uWidth, 1.0));
  vec2 n = normalize(vec2(-dy, 1.0));
  float tw = sin(TAU * u * 1.1 - uTime * 0.7 + 0.8);
  float hw = uHalf * (0.28 + 0.72 * abs(tw));
  float ext = hw + 1.0;
  vec2 p = vec2(u * uWidth, y) + n * ext * side;
  vDist = ext * side;
  vHalf = hw;
  vFace = tw;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 0.0, 1.0);
}
`;

const RIBBON_FRAG = /* glsl */ `
uniform vec3 uFront;
uniform vec3 uBack;
uniform float uOpacity;
varying float vDist;
varying float vHalf;
varying float vFace;
void main() {
  float edge = 1.0 - smoothstep(vHalf - 0.6, vHalf + 0.6, abs(vDist));
  vec3 col = mix(uBack, uFront, smoothstep(-0.2, 0.2, vFace));
  col *= 0.82 + 0.18 * abs(vFace);
  gl_FragColor = vec4(col, edge * uOpacity);
}
`;

function barGeometry(P: ThreeParts) {
  const pos = new Float32Array(MAX_BARS * 4 * 3);
  const idx = new Uint16Array(MAX_BARS * 6);
  for (let i = 0; i < MAX_BARS; i++) {
    const corners = [0, 0, 1, 0, 1, 1, 0, 1];
    for (let c = 0; c < 4; c++) {
      pos.set([corners[c * 2], corners[c * 2 + 1], i], (i * 4 + c) * 3);
    }
    const v = i * 4;
    idx.set([v, v + 1, v + 2, v, v + 2, v + 3], i * 6);
  }
  const g = new P.BufferGeometry();
  g.setAttribute('position', new P.BufferAttribute(pos, 3));
  g.setIndex(new P.BufferAttribute(idx, 1));
  return g;
}

function ribbonGeometry(P: ThreeParts) {
  const n = RIBBON_SEGMENTS + 1;
  const pos = new Float32Array(n * 2 * 3);
  const idx = new Uint16Array(RIBBON_SEGMENTS * 6);
  for (let i = 0; i < n; i++) {
    const u = i / RIBBON_SEGMENTS;
    pos.set([u, -1, 0, u, 1, 0], i * 6);
    if (i < RIBBON_SEGMENTS) {
      const v = i * 2;
      // counter-clockwise in screen space (front faces; three culls back faces by default)
      idx.set([v, v + 2, v + 3, v, v + 3, v + 1], i * 6);
    }
  }
  const g = new P.BufferGeometry();
  g.setAttribute('position', new P.BufferAttribute(pos, 3));
  g.setIndex(new P.BufferAttribute(idx, 1));
  return g;
}

export function startSoundWave(o: SoundWaveOptions): SoundWaveHandle {
  const { parts: P, canvas, gl, wrap, stage } = o;
  const renderer = new P.WebGLRenderer({ canvas, context: gl, antialias: true, alpha: true, premultipliedAlpha: true, powerPreference: 'low-power' });
  renderer.setClearColor(0x000000, 0);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, MAX_DPR));

  const scene = new P.Scene();
  const camera = new P.OrthographicCamera(0, 1, 1, 0, -10, 10);

  const barUniforms = {
    uTime: { value: STATIC_T },
    uCount: { value: 0 },
    uPitch: { value: WAVE.pitch },
    uBarW: { value: WAVE.barW },
    uMaxH: { value: 1 },
    uMinH: { value: WAVE.minH },
    uX0: { value: 0 },
    uLow: { value: rgb(0x127a68) },
    uHigh: { value: rgb(0x2aa489) },
    uPeak: { value: rgb(0xe8692c) },
    uPeakAt: { value: WAVE.peak },
    uOpacity: { value: 0.62 },
  };
  const bars = new P.Mesh(
    barGeometry(P),
    new P.ShaderMaterial({ uniforms: barUniforms, vertexShader: BAR_VERT, fragmentShader: BAR_FRAG, transparent: true, depthTest: false, depthWrite: false }),
  );
  bars.frustumCulled = false;

  const ribbonUniforms = {
    uTime: { value: STATIC_T },
    uWidth: { value: 1 },
    uHeight: { value: 1 },
    uCenter: { value: WAVE.ribbonY },
    uAmp: { value: WAVE.ribbonAmp },
    uHalf: { value: WAVE.ribbonHalf },
    uFront: { value: rgb(0xe8692c) },
    uBack: { value: rgb(0xa8582c) },
    uOpacity: { value: 0.88 },
  };
  const ribbon = new P.Mesh(
    ribbonGeometry(P),
    new P.ShaderMaterial({ uniforms: ribbonUniforms, vertexShader: RIBBON_VERT, fragmentShader: RIBBON_FRAG, transparent: true, depthTest: false, depthWrite: false }),
  );
  ribbon.frustumCulled = false;
  ribbon.renderOrder = 1;
  scene.add(bars, ribbon);

  let width = 0;
  let height = 0;
  let t = STATIC_T;
  let raf = 0;
  let last = 0;
  let frames = 0;
  let cpu = 0;
  let onScreen = false;
  let disposed = false;
  let state: MotionState | null = null;

  const draw = () => {
    if (!width || !height) return;
    barUniforms.uTime.value = t;
    ribbonUniforms.uTime.value = t;
    const t0 = performance.now();
    renderer.render(scene, camera);
    const dt = performance.now() - t0;
    frames += 1;
    // Moving average of CPU time per frame, ignoring the first frames (shader compilation).
    if (frames > 10) cpu = cpu ? cpu * 0.95 + dt * 0.05 : dt;
    wrap.motionFrames = frames;
    wrap.motionCpuMs = cpu;
    wrap.motionDrawCalls = renderer.info.render.calls;
  };

  const resize = (w: number, h: number) => {
    width = Math.round(w);
    height = Math.round(h);
    if (!width || !height) return;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, MAX_DPR));
    renderer.setSize(width, height, false);
    camera.right = width;
    camera.top = height;
    camera.updateProjectionMatrix();
    const count = Math.min(MAX_BARS, Math.floor(width / WAVE.pitch));
    barUniforms.uCount.value = count;
    barUniforms.uX0.value = width - count * WAVE.pitch + (WAVE.pitch - WAVE.barW) / 2;
    barUniforms.uMaxH.value = height * WAVE.maxH;
    ribbonUniforms.uWidth.value = width;
    ribbonUniforms.uHeight.value = height;
    // Repaint at once so a paused visual is never shown stretched.
    draw();
  };

  const tick = (now: number) => {
    raf = requestAnimationFrame(tick);
    const dt = last ? Math.min((now - last) / 1000, 0.1) : 0;
    last = now;
    t += dt;
    draw();
  };

  const setState = (s: MotionState) => {
    if (s === state) return;
    state = s;
    wrap.dataset.motionState = s;
  };

  /** Run only while the visual is on screen and the tab is visible. */
  const update = () => {
    if (disposed) return;
    const run = onScreen && !document.hidden;
    if (run && !raf) {
      last = 0;
      raf = requestAnimationFrame(tick);
    } else if (!run && raf) {
      cancelAnimationFrame(raf);
      raf = 0;
    }
    setState(run ? 'running' : 'paused');
  };

  const ro = new ResizeObserver((entries) => {
    const r = entries[entries.length - 1].contentRect;
    resize(r.width, r.height);
  });
  ro.observe(stage);
  const io = new IntersectionObserver((entries) => {
    onScreen = entries[entries.length - 1].isIntersecting;
    update();
  });
  io.observe(wrap);
  document.addEventListener('visibilitychange', update);

  const lost = (e: Event) => {
    e.preventDefault();
    stop();
    o.onContextLost();
  };
  canvas.addEventListener('webglcontextlost', lost);

  const r0 = stage.getBoundingClientRect();
  resize(r0.width, r0.height);
  setState('paused');

  function stop() {
    if (raf) cancelAnimationFrame(raf);
    raf = 0;
    ro.disconnect();
    io.disconnect();
    document.removeEventListener('visibilitychange', update);
  }

  return {
    dispose() {
      if (disposed) return;
      disposed = true;
      stop();
      canvas.removeEventListener('webglcontextlost', lost);
      scene.traverse((obj) => {
        const m = obj as Mesh;
        if (m.isMesh) {
          m.geometry.dispose();
          (Array.isArray(m.material) ? m.material : [m.material]).forEach((mat) => mat.dispose());
        }
      });
      scene.clear();
      renderer.dispose();
      // Give the context back now instead of waiting for GC (browsers cap live WebGL contexts).
      if (!gl.isContextLost()) renderer.forceContextLoss();
      canvas.remove();
      delete wrap.dataset.motionState;
    },
  };
}

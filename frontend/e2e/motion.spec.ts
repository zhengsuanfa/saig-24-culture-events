import { test, expect, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { createDemo, loginWithToken, noHorizontalOverflow, watchPage, type Demo } from './helpers';

/**
 * Motion polish: operator hero sound-wave (three.js, lazy) + module transitions, and the CSS-only
 * speaker ripple on the public register page. Decorative only — these tests check that it never
 * gets in the way: static fallback without WebGL, nothing animated under reduced motion, render
 * loop paused when hidden/off-screen, WebGL contexts released on route changes, never above a
 * control, consent notice fully readable.
 *
 * Creates at most one demo session (rate-limited API). E2E_MOTION_DEMO='<json of a demo session>'
 * reuses an existing one. MOTION_EVIDENCE_DIR=<dir> also writes the evidence screenshots.
 */

let demo: Demo;

test.beforeAll(async ({ playwright }) => {
  if (process.env.E2E_MOTION_DEMO) {
    demo = JSON.parse(process.env.E2E_MOTION_DEMO);
    return;
  }
  const rc = await playwright.request.newContext();
  demo = await createDemo(rc);
  await rc.dispose();
});

const planPath = () => `/manage/${demo.event_id}/plan`;

async function evidence(page: Page, name: string) {
  const dir = process.env.MOTION_EVIDENCE_DIR;
  if (!dir) return;
  fs.mkdirSync(dir, { recursive: true });
  await page.screenshot({ path: path.join(dir, name) });
}

/** Requests for the three.js chunk (dev: /node_modules/.vite/deps/three.js, build: three.module-*.js). */
function trackThree(page: Page) {
  const urls: string[] = [];
  page.on('request', (r) => {
    if (/\/three(\.module)?[-.][^/]*\.js|\/deps\/three\.js/.test(r.url())) urls.push(r.url());
  });
  return urls;
}

/** Counts WebGL contexts created / lost, rAF calls and Web Animations started on <main>. */
async function instrument(page: Page) {
  await page.addInitScript(() => {
    const w = window as unknown as { __probe: { gl: number; lost: number; raf: number; mainAnims: number } };
    w.__probe = { gl: 0, lost: 0, raf: 0, mainAnims: 0 };
    const getContext = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
      const ctx = (getContext as (...a: unknown[]) => unknown).call(this, type, ...rest);
      const c = this as HTMLCanvasElement & { __counted?: boolean };
      if (ctx && /webgl/i.test(String(type)) && !c.__counted) {
        c.__counted = true;
        w.__probe.gl += 1;
        c.addEventListener('webglcontextlost', () => (w.__probe.lost += 1));
      }
      return ctx;
    } as typeof getContext;
    const raf = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb: FrameRequestCallback) => {
      w.__probe.raf += 1;
      return raf(cb);
    };
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (this: Element, ...args: Parameters<Element['animate']>) {
      if (this.id === 'main') w.__probe.mainAnims += 1;
      return animate.apply(this, args);
    };
  });
}

const probe = (page: Page) => page.evaluate(() => (window as unknown as { __probe: { gl: number; lost: number; raf: number; mainAnims: number } }).__probe);
const frames = (page: Page) => page.locator('.motion-wave').evaluate((el) => (el as HTMLElement & { motionFrames?: number }).motionFrames ?? 0);

test.describe('运营端主视觉', () => {
  test.use({ viewport: { width: 1440, height: 800 } });

  test('WebGL 不可用：静态回退，策划页照常可用，不加载 three.js，无报错', async ({ page }) => {
    await page.addInitScript(() => {
      const getContext = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
        if (/webgl/i.test(String(type))) return null;
        return (getContext as (...a: unknown[]) => unknown).call(this, type, ...rest);
      } as typeof getContext;
    });
    const problems = watchPage(page);
    const three = trackThree(page);
    await loginWithToken(page, demo, planPath());
    await expect(page.getByTestId('plan-timeline')).toBeVisible();

    const wrap = page.locator('.motion-wave');
    await expect(wrap).toHaveAttribute('data-motion-reason', 'no-webgl');
    await expect(wrap).toHaveAttribute('data-motion', 'static');
    await expect(wrap).toHaveAttribute('aria-hidden', 'true');
    await expect(page.getByTestId('motion-fallback')).toBeVisible();
    await expect(page.getByTestId('motion-canvas')).toHaveCount(0);
    await expect(page.locator('.motion-wave canvas')).toHaveCount(0);
    await evidence(page, '05-ops-plan-fallback.png');

    // the page still works around the static frame
    await page.getByTestId('edit-event').click();
    await expect(page.getByTestId('edit-event-dialog')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('edit-event-dialog')).toBeHidden();
    expect(three, 'three.js must not be downloaded without WebGL').toEqual([]);
    expect(problems).toEqual([]);
  });

  test('减少动态：不加载 three.js、无 rAF 循环、模块切换无过渡', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await instrument(page);
    const problems = watchPage(page);
    const three = trackThree(page);
    await loginWithToken(page, demo, planPath());
    await expect(page.getByTestId('plan-timeline')).toBeVisible();

    const wrap = page.locator('.motion-wave');
    await expect(wrap).toHaveAttribute('data-motion', 'reduced');
    await expect(page.getByTestId('motion-fallback')).toBeVisible();
    await expect(page.getByTestId('motion-canvas')).toHaveCount(0);
    await expect(page.locator('main#main')).toHaveAttribute('data-route-motion', 'off');

    await page.waitForTimeout(500);
    const r0 = (await probe(page)).raf;
    await page.waitForTimeout(1000);
    const r1 = (await probe(page)).raf;
    expect(r1 - r0, 'no animation loop under reduced motion').toBeLessThan(5);

    await page.locator('.sidebar').getByRole('link', { name: '宣传素材' }).click();
    await expect(page).toHaveURL(/\/materials$/);
    await expect(page.locator('main#main h1, main#main h2').first()).toBeVisible();
    await page.locator('.sidebar').getByRole('link', { name: '活动策划' }).click();
    await expect(page).toHaveURL(/\/plan$/);
    await expect(wrap).toHaveAttribute('data-motion', 'reduced');
    const p = await probe(page);
    expect(p.mainAnims, 'no route transition under reduced motion').toBe(0);
    expect(p.gl).toBe(0);
    expect(three).toEqual([]);
    expect(problems).toEqual([]);
  });

  test('WebGL：装饰性画布不挡控件、离屏/隐藏暂停、切换模块释放上下文、无报错', async ({ page }) => {
    await instrument(page);
    const problems = watchPage(page);
    const glNoise: string[] = [];
    page.on('console', (m) => {
      if (/too many active webgl contexts|context lost|webgl: /i.test(m.text())) glNoise.push(`${m.type()}: ${m.text()}`);
    });
    await loginWithToken(page, demo, planPath());
    await expect(page.getByTestId('plan-timeline')).toBeVisible();

    const wrap = page.locator('.motion-wave');
    await expect(wrap).toHaveAttribute('data-motion', 'webgl', { timeout: 30_000 });
    const stage = page.getByTestId('motion-canvas');
    const canvas = stage.locator('canvas');
    await expect(canvas).toHaveCount(1);
    await expect(page.getByTestId('motion-fallback')).toHaveCount(0);
    await expect(wrap).toHaveAttribute('aria-hidden', 'true');
    await expect(canvas).toHaveAttribute('aria-hidden', 'true');
    await expect(wrap).toHaveCSS('pointer-events', 'none');
    await expect(canvas).toHaveCSS('pointer-events', 'none');
    expect(await canvas.evaluate((c) => (c as HTMLCanvasElement).tabIndex)).toBe(-1);
    await expect(page.locator('main#main')).toHaveAttribute('data-route-motion', 'on');

    // device pixel ratio capped at 2, render loop running, small scene
    const dims = await canvas.evaluate((c) => {
      const el = c as HTMLCanvasElement;
      const r = el.getBoundingClientRect();
      return { ratio: el.width / r.width, w: r.width };
    });
    expect(dims.w).toBeGreaterThan(100);
    expect(dims.ratio).toBeLessThanOrEqual(2.01);
    await expect.poll(() => frames(page)).toBeGreaterThan(30);
    const stats = await wrap.evaluate((el) => {
      const e = el as HTMLElement & { motionDrawCalls?: number; motionCpuMs?: number };
      return { calls: e.motionDrawCalls ?? -1, cpu: e.motionCpuMs ?? -1 };
    });
    expect(stats.calls).toBeGreaterThan(0);
    expect(stats.calls).toBeLessThanOrEqual(4);
    // CPU cost per frame (moving average); target < 2 ms, generous bound for a loaded CI box.
    expect(stats.cpu).toBeLessThan(4);
    test.info().annotations.push({ type: 'motion', description: `drawCalls=${stats.calls} cpuMsPerFrame=${stats.cpu.toFixed(3)} dprRatio=${dims.ratio.toFixed(2)}` });
    await evidence(page, '01-ops-plan-1440.png');

    // never lies over a control, and pointer hits go through it
    const overlaps = await page.evaluate(() => {
      const w = document.querySelector('.motion-wave')!.getBoundingClientRect();
      const hits: string[] = [];
      for (const el of document.querySelectorAll('a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])')) {
        const r = el.getBoundingClientRect();
        if (!r.width || !r.height) continue;
        if (r.left < w.right && r.right > w.left && r.top < w.bottom && r.bottom > w.top) hits.push(el.outerHTML.slice(0, 100));
      }
      const hit = document.elementFromPoint(w.left + w.width / 2, w.top + w.height / 2);
      return { hits, centre: hit ? hit.tagName + '.' + String(hit.className) : '' };
    });
    expect(overlaps.hits).toEqual([]);
    expect(overlaps.centre).not.toMatch(/motion|CANVAS/);
    // the nearest controls (hero buttons) still take real clicks
    await page.getByTestId('edit-event').click();
    await expect(page.getByTestId('edit-event-dialog')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('edit-event-dialog')).toBeHidden();
    // canvas never takes keyboard focus
    for (let i = 0; i < 12; i++) {
      await page.keyboard.press('Tab');
      expect(await page.evaluate(() => !!document.activeElement?.closest('.motion-wave'))).toBe(false);
    }

    // paused while off-screen …
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await expect(wrap).toHaveAttribute('data-motion-state', 'paused');
    let f0 = await frames(page);
    await page.waitForTimeout(600);
    expect(await frames(page)).toBe(f0);
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect(wrap).toHaveAttribute('data-motion-state', 'running');
    await expect.poll(() => frames(page)).toBeGreaterThan(f0);

    // … and while the tab is hidden
    await page.evaluate(() => {
      Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await expect(wrap).toHaveAttribute('data-motion-state', 'paused');
    f0 = await frames(page);
    await page.waitForTimeout(600);
    expect(await frames(page)).toBe(f0);
    await page.evaluate(() => {
      delete (document as unknown as { hidden?: boolean }).hidden;
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await expect(wrap).toHaveAttribute('data-motion-state', 'running');

    // hidden in print
    await page.emulateMedia({ media: 'print' });
    await expect(wrap).toBeHidden();
    await page.emulateMedia({ media: 'screen' });
    await expect(wrap).toBeVisible();

    // plan → materials → plan (×3): one live context at a time, every old one released
    for (let i = 0; i < 3; i++) {
      const before = (await probe(page)).mainAnims;
      await page.locator('.sidebar').getByRole('link', { name: '宣传素材' }).click();
      await expect(page).toHaveURL(/\/materials$/);
      await expect(page.locator('.motion-wave')).toHaveCount(0);
      await expect(page.locator('canvas[data-engine]')).toHaveCount(0);
      expect((await probe(page)).mainAnims, 'module change runs the enter transition').toBeGreaterThan(before);
      if (i === 0) {
        await page.setViewportSize({ width: 1280, height: 800 });
        await page.waitForTimeout(400);
        await evidence(page, '02-ops-materials-1280.png');
        await page.setViewportSize({ width: 1440, height: 800 });
      }
      await page.locator('.sidebar').getByRole('link', { name: '活动策划' }).click();
      await expect(page).toHaveURL(/\/plan$/);
      await expect(wrap).toHaveAttribute('data-motion', 'webgl', { timeout: 30_000 });
    }
    await expect.poll(async () => {
      const p = await probe(page);
      return p.gl - p.lost;
    }).toBe(1);
    expect((await probe(page)).gl).toBe(4);
    await expect(page.locator('canvas[data-engine]')).toHaveCount(1);
    await noHorizontalOverflow(page);

    // switching the OS to reduced motion at runtime tears the live scene down
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await expect(wrap).toHaveAttribute('data-motion', 'reduced');
    await expect(page.locator('canvas[data-engine]')).toHaveCount(0);
    await expect.poll(async () => {
      const p = await probe(page);
      return p.gl - p.lost;
    }).toBe(0);
    const f1 = await frames(page);
    await page.waitForTimeout(500);
    expect(await frames(page)).toBe(f1);
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await expect(wrap).toHaveAttribute('data-motion', 'webgl', { timeout: 30_000 });
    expect(glNoise).toEqual([]);

    // the browser dropping the context (GPU reset) degrades to the static frame
    await page.locator('canvas[data-engine]').evaluate((c) => (c as HTMLCanvasElement).getContext('webgl2')?.getExtension('WEBGL_lose_context')?.loseContext());
    await expect(wrap).toHaveAttribute('data-motion-reason', 'context-lost');
    await expect(wrap).toHaveAttribute('data-motion', 'static');
    await expect(page.getByTestId('motion-fallback')).toBeVisible();
    await expect(page.locator('canvas[data-engine]')).toHaveCount(0);
    await expect(page.getByTestId('plan-timeline')).toBeVisible();
    expect(problems).toEqual([]);
  });
});

test.describe('小结页主视觉（高 DPR 屏）', () => {
  test.use({ deviceScaleFactor: 3 });
  for (const vp of [
    { width: 1440, height: 900 },
    { width: 1280, height: 800 },
  ]) {
    test(`小结页 ${vp.width}px@3x：同一主视觉，像素比封顶 2，不横向溢出`, async ({ page }) => {
      await page.setViewportSize(vp);
      const problems = watchPage(page);
      await loginWithToken(page, demo, `/manage/${demo.event_id}/report`);
      await expect(page.getByTestId('report-status')).toBeVisible();
      const wrap = page.locator('.motion-wave');
      await expect(wrap).toHaveAttribute('data-motion', 'webgl', { timeout: 30_000 });
      const box = await wrap.boundingBox();
      const text = await page.locator('.hero__text').boundingBox();
      expect(box && text && box.x >= text.x + text.width - 1).toBe(true);
      const ratio = await page.locator('[data-testid="motion-canvas"] canvas').evaluate((c) => (c as HTMLCanvasElement).width / c.getBoundingClientRect().width);
      expect(ratio).toBeGreaterThan(1.9);
      expect(ratio).toBeLessThanOrEqual(2.01);
      await noHorizontalOverflow(page);
      expect(problems).toEqual([]);
    });
  }
});

test.describe('公众报名页轻量动效', () => {
  for (const vp of [
    { width: 456, height: 864, shot: '03-register-456.png' },
    { width: 320, height: 640, shot: '04-register-320.png' },
  ]) {
    test(`${vp.width}px：用途告知与同意完整可见、提交按钮 ≥44px、无横向溢出`, async ({ page }) => {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      const problems = watchPage(page);
      await page.goto(`/events/${demo.slug}/register`);
      await expect(page.getByTestId('register-form')).toBeVisible();

      // lightweight: no canvas / WebGL / three.js on the public page
      await expect(page.locator('canvas')).toHaveCount(0);
      const ripple = page.getByTestId('register-ripple');
      await expect(ripple).toHaveAttribute('aria-hidden', 'true');
      await expect(ripple).toHaveCSS('pointer-events', 'none');
      await expect(ripple).toBeVisible();
      // seek the CSS ripple to a frame where all three arcs show, for a representative screenshot
      await ripple.evaluate((el) => el.getAnimations({ subtree: true }).forEach((a) => (a.currentTime = 1500)));
      await evidence(page, vp.shot);

      // ripple stays inside the hero art, far from the form
      const rb = (await ripple.boundingBox())!;
      const art = (await page.locator('.m-art').boundingBox())!;
      expect(rb.y + rb.height).toBeLessThanOrEqual(art.y + art.height);
      expect(rb.x + rb.width).toBeLessThanOrEqual(vp.width);

      // scroll to the form: consent + purpose notice fully visible and not covered
      const consentLabel = page.locator('label.m-consent');
      const notice = page.locator('#rf-privacy');
      const submit = page.getByTestId('register-submit');
      await submit.evaluate((el) => el.scrollIntoView({ block: 'center' }));
      await expect(page.getByTestId('register-consent')).toBeInViewport();
      await expect(consentLabel).toBeInViewport({ ratio: 1 });
      await expect(notice).toBeInViewport({ ratio: 1 });
      for (const loc of [page.getByTestId('register-consent'), consentLabel.locator('span'), notice]) {
        const free = await loc.evaluate((el) => {
          const r = el.getBoundingClientRect();
          const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          return !!hit && (hit === el || el.contains(hit) || hit.contains(el));
        });
        expect(free, 'consent / notice must not be covered').toBe(true);
      }
      await expect(notice).toContainText('仅用于本次活动');
      const sb = (await submit.boundingBox())!;
      expect(sb.height).toBeGreaterThanOrEqual(44);
      await noHorizontalOverflow(page);

      // reduced motion: ripple is still; print: hidden
      await page.emulateMedia({ reducedMotion: 'reduce' });
      expect(await ripple.evaluate((el) => el.getAnimations({ subtree: true }).length)).toBe(0);
      await page.emulateMedia({ reducedMotion: 'no-preference', media: 'print' });
      await expect(ripple).toBeHidden();
      await page.emulateMedia({ media: 'screen' });
      expect(problems).toEqual([]);
    });
  }
});

import { expect, type Page, type APIRequestContext, type TestInfo } from '@playwright/test';
import { PNG } from 'pngjs';
import jsQR from 'jsqr';
import fs from 'node:fs';

export const API = (process.env.E2E_API || 'http://127.0.0.1:9124') + '/api/v1';

export type Demo = { demo_id: string; token: string; event_id: string; slug: string; register_url: string };

export async function createDemo(request: APIRequestContext): Promise<Demo> {
  const r = await request.post(`${API}/demo/sessions`);
  expect(r.status()).toBe(201);
  return r.json();
}

export async function apiAs(request: APIRequestContext, demo: Demo, method: 'GET' | 'POST' | 'PATCH', path: string, data?: unknown) {
  const r = await request.fetch(`${API}${path}`, { method, data, headers: { Authorization: `Bearer ${demo.token}` } });
  return r;
}

/** Track browser console errors and failed requests; unexpected ones fail the test. */
export function watchPage(page: Page, allow: RegExp[] = []) {
  const problems: string[] = [];
  page.on('console', (m) => {
    if (m.type() === 'error' && !allow.some((a) => a.test(m.text()))) problems.push(`console: ${m.text()}`);
  });
  page.on('pageerror', (e) => problems.push(`pageerror: ${e.message}`));
  page.on('response', (r) => {
    const u = r.url();
    if (r.status() >= 500 && !allow.some((a) => a.test(u))) problems.push(`HTTP ${r.status()} ${u}`);
  });
  page.on('requestfailed', (r) => {
    const f = r.failure()?.errorText || '';
    if (!/ERR_ABORTED|NS_BINDING_ABORTED/.test(f) && !allow.some((a) => a.test(r.url()))) problems.push(`requestfailed ${r.url()} ${f}`);
  });
  return problems;
}

export async function loginWithToken(page: Page, demo: Demo, next: string) {
  await page.goto(`/login?token=${encodeURIComponent(demo.token)}&next=${encodeURIComponent(next)}`);
  await page.waitForURL((u) => u.pathname === next.split('?')[0], { timeout: 20000 });
}

export function decodeQr(file: string): string | null {
  const png = PNG.sync.read(fs.readFileSync(file));
  const r = jsQR(new Uint8ClampedArray(png.data), png.width, png.height);
  return r ? r.data : null;
}

export async function pdfText(file: string): Promise<{ text: string; flat: string; pages: number }> {
  const pdfjs = await import('pdfjs-dist/legacy/build/pdf.mjs');
  const doc = await pdfjs.getDocument({ data: new Uint8Array(fs.readFileSync(file)), useSystemFonts: false }).promise;
  let text = '';
  for (let i = 1; i <= doc.numPages; i++) {
    const c = await (await doc.getPage(i)).getTextContent();
    text += c.items.map((it: any) => it.str).join('') + '\n';
  }
  // pdf.js splits letter-spaced (tracked) runs into per-glyph items separated by spaces;
  // `flat` removes all whitespace so content can be compared exactly.
  return { text, flat: text.replace(/\s+/g, ''), pages: doc.numPages };
}

export async function saveDownload(page: Page, trigger: () => Promise<unknown>, info: TestInfo, name: string) {
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 60000 }), trigger()]);
  const p = info.outputPath(name || dl.suggestedFilename());
  await dl.saveAs(p);
  return { path: p, suggested: dl.suggestedFilename() };
}

export async function noHorizontalOverflow(page: Page) {
  const [sw, iw] = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(sw, 'page must not scroll horizontally').toBeLessThanOrEqual(iw + 1);
}

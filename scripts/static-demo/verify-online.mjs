// Check the deployed static demo in real Chrome (no mocks): every page shows the static-demo banner,
// 0 console errors, no request to 127.0.0.1/localhost or the model gateway, the register page refuses
// submissions, the poster QR decodes to the site's own demo register page. Screenshots + JSON -> evidence/deploy/.
//   node scripts/static-demo/verify-online.mjs [https://saig-24-culture-events.netlify.app]
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const require = createRequire(path.join(ROOT, 'frontend', 'package.json'));
const { chromium } = require('playwright-core');
const jsQR = require('jsqr');
const { PNG } = require('pngjs');
const ORIGIN = (process.argv[2] || 'https://saig-24-culture-events.netlify.app').replace(/\/$/, '');
const OUT = path.join(ROOT, 'evidence', 'deploy', process.env.CHECK_LABEL || '');
fs.mkdirSync(OUT, { recursive: true });
const BANNER = '线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行（见 README）';

const idx = await (await fetch(ORIGIN + '/demo/index.json')).json();
const E = idx.event_id, SLUG = idx.slug;
const result = { origin: ORIGIN, checked_at: new Date().toISOString(), snapshot_generated_at: idx.generated_at, pages: [], hosts: [], checks: [] };
const check = (ok, what) => { result.checks.push({ ok: !!ok, what }); console.log((ok ? '✓ ' : '✗ ') + what); };

// poster QR -> the site's own demo register page
const posterFile = idx.entries[`GET /public/events/${SLUG}/poster.png`].file;
const png = PNG.sync.read(Buffer.from(await (await fetch(`${ORIGIN}/demo/${posterFile}`)).arrayBuffer()));
const qr = jsQR(new Uint8ClampedArray(png.data), png.width, png.height);
check(qr && qr.data === `${ORIGIN}/events/${SLUG}/register`, `海报二维码解码 = ${qr && qr.data}`);

const browser = await chromium.launch({ channel: 'chrome', headless: true });
const hosts = new Set();
const PAGES = [
  ['01-home', '/', 1440, 'main'],
  ['02-plan', `/manage/${E}/plan`, 1440, '[data-testid=plan-timeline]'],
  ['03-materials', `/manage/${E}/materials`, 1440, '[data-testid=poster-img]'],
  ['04-registrations', `/manage/${E}/registrations`, 1440, '[data-testid=reg-table]'],
  ['05-report', `/manage/${E}/report`, 1440, '[data-testid=report-rate]'],
  ['06-judge', '/judge', 1440, 'section#cases'],
  ['07-register-456', `/events/${SLUG}/register`, 456, '[data-testid=register-form]'],
  ['08-summary', `/events/${SLUG}/summary`, 1440, 'main'],
];
for (const [name, url, width, sel] of PAGES) {
  const ctx = await browser.newContext({ viewport: { width, height: width === 456 ? 864 : 960 }, deviceScaleFactor: width === 456 ? 2 : 1 });
  const page = await ctx.newPage();
  const errors = [], bad = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text().slice(0, 200)); });
  page.on('pageerror', (e) => errors.push(String(e).slice(0, 200)));
  page.on('request', (r) => {
    const u = new URL(r.url());
    if (u.protocol === 'blob:' || u.protocol === 'data:') return; // in-page object URLs (poster previews), not network
    hosts.add(u.host);
    if ((u.host !== new URL(ORIGIN).host && /^(127\.0\.0\.1|localhost)/.test(u.hostname)) || /markyin/.test(u.hostname)) bad.push(r.url());
  });
  page.on('response', (r) => { if (r.status() >= 400) errors.push(`${r.status()} ${r.url()}`); });
  await page.goto(ORIGIN + url, { waitUntil: 'networkidle' });
  let shown = true;
  try { await page.locator(sel).first().waitFor({ timeout: 20000 }); } catch { shown = false; }
  await page.waitForTimeout(1200);
  const banner = await page.getByTestId('static-demo-banner').innerText().catch(() => '');
  const rec = { name, url, width, content_visible: shown, banner: banner === BANNER, console_errors: errors, local_or_gateway_requests: bad };
  if (name === '07-register-456') {
    const btn = page.getByTestId('register-submit');
    rec.submit_text = (await btn.innerText()).trim();
    rec.submit_disabled = await btn.isDisabled();
  }
  if (name === '03-materials') rec.qr_note = await page.getByTestId('static-qr-note').innerText().catch(() => '');
  if (name === '02-plan') rec.plan_source = await page.getByTestId('plan-source').innerText().catch(() => '');
  await page.screenshot({ path: path.join(OUT, name + '.png'), fullPage: false });
  result.pages.push(rec);
  check(shown && rec.banner && !errors.length && !bad.length, `${name} ${width}px：内容可见、横幅可见、控制台/HTTP 错误 ${errors.length}、本地/模型网关请求 ${bad.length}`);
  await ctx.close();
}
const reg = result.pages.find((p) => p.name === '07-register-456');
check(reg.submit_disabled && reg.submit_text.includes('演示版不接收报名'), `报名按钮：「${reg.submit_text}」，禁用 = ${reg.submit_disabled}`);
const mat = result.pages.find((p) => p.name === '03-materials');
check(/演示报名页/.test(mat.qr_note || ''), '素材页注明：扫码打开的是演示报名页');

// a write action must say "run locally", never pretend to succeed
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 960 } });
  const page = await ctx.newPage();
  await page.goto(`${ORIGIN}/manage/${E}/report`, { waitUntil: 'networkidle' });
  await page.getByTestId('report-pdf').click();
  const msg = await page.getByText('请本地运行').first().innerText({ timeout: 10000 }).catch(() => '');
  check(/静态演示版/.test(msg), `写操作（导出小结 PDF）提示：${msg.slice(0, 60)}`);
  await ctx.close();
}
await browser.close();
result.hosts = [...hosts].sort();
check(result.hosts.every((h) => h === new URL(ORIGIN).host), `浏览器只请求了本站：${result.hosts.join(', ')}`);
fs.writeFileSync(path.join(OUT, 'online-check.json'), JSON.stringify(result, null, 1));
const failed = result.checks.filter((c) => !c.ok).length;
console.log(`${result.checks.length - failed}/${result.checks.length} passed -> evidence/deploy/`);
process.exit(failed ? 1 : 0);

// Capture real application screenshots (not design images) into evidence/.
// Usage (stack running): node scripts/capture_evidence.mjs [webBase] [apiBase]
// Run from repo root; resolves @playwright/test from frontend/node_modules.
import { createRequire } from 'node:module';
import path from 'node:path';
import fs from 'node:fs';
const require = createRequire(path.resolve('frontend/package.json'));
const { chromium } = require('@playwright/test');

const WEB = process.argv[2] || 'http://127.0.0.1:5124';
const API = (process.argv[3] || 'http://127.0.0.1:8124') + '/api/v1';
const OUT = path.resolve('evidence');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function j(method, url, token, body) {
  const r = await fetch(API + url, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) throw new Error(`${method} ${url} → ${r.status} ${await r.text()}`);
  return r.json();
}

const demo = await j('POST', '/demo/sessions');
const T = demo.token;
const log = { demo_id: demo.demo_id, event_id: demo.event_id, web: WEB, captured_at: new Date().toISOString(), shots: [] };
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const ops = await browser.newContext({ viewport: { width: 1586, height: 992 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai', deviceScaleFactor: 1 });
const page = await ops.newPage();
const errors = [];
page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
page.on('pageerror', (e) => errors.push(e.message));
await page.goto(`${WEB}/login?token=${encodeURIComponent(T)}&next=${encodeURIComponent(`/manage/${demo.event_id}/plan`)}`);
await page.waitForURL(/\/plan/);
await page.getByTestId('plan-timeline').waitFor();
await sleep(800);
// wait for the operator hero visual to settle (three.js canvas, or its static fallback) so the shot shows the final UI
const heroSettled = async (p) => {
  await p.waitForFunction(() => { const w = document.querySelector('.motion-wave'); return !w || w.getAttribute('data-motion-reason') !== 'pending'; }, null, { timeout: 30000 });
  await sleep(1200);
  return p.evaluate(() => document.querySelector('.motion-wave')?.getAttribute('data-motion') || 'none');
};
log.hero_motion = {};
const shot = async (p, name, note) => { await p.screenshot({ path: path.join(OUT, name) }); log.shots.push({ file: `evidence/${name}`, url: p.url().replace(/token=[^&]+/, 'token=***'), note }); };
log.hero_motion.plan = await heroSettled(page);
await shot(page, '01-plan.png', '活动策划案（规则引擎方案、负责人、节点、设备、预算、预案、校验）');

await page.goto(`${WEB}/manage/${demo.event_id}/materials`);
await page.getByTestId('poster-img').waitFor();
await page.waitForFunction(() => { const i = document.querySelector('[data-testid="poster-img"]'); return i && i.complete && i.naturalWidth > 0; });
await sleep(600);
await shot(page, '02-materials.png', '宣传文案与活动海报（服务端渲染 PNG，二维码指向报名页）');

const mob = await browser.newContext({ viewport: { width: 456, height: 864 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai', isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
const mp = await mob.newPage();
mp.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
await mp.goto(`${WEB}/events/${demo.slug}/register`);
await mp.getByTestId('register-form').waitFor();
await sleep(800);
await shot(mp, '03-register.png', '公众手机报名页 456×864（用途告知与明确同意）');
await mp.screenshot({ path: path.join(OUT, 'screens', '03-register-full.png'), fullPage: true });

// reminders: advance the demo clock to the day before 14:00 and let the worker deliver
await j('POST', `/demo/sessions/${demo.demo_id}/clock`, T, { preset: 'reminder' });
for (let i = 0; i < 40; i++) {
  const n = await j('GET', `/events/${demo.event_id}/notifications?page_size=1`, T);
  const r = n.stats?.reminder || {};
  if ((r.delivered || 0) >= 20) break;
  await sleep(500);
}
await page.goto(`${WEB}/manage/${demo.event_id}/registrations`);
await page.getByTestId('reg-table').waitFor();
await sleep(800);
await shot(page, '04-registrations.png', '报名管理与自动提醒（脱敏名单、余位、确认/行前提醒已送达本地收件器）');

await j('POST', `/demo/sessions/${demo.demo_id}/fixture-checkins`, T);
await j('POST', `/demo/sessions/${demo.demo_id}/clock`, T, { preset: 'event_end' });
await page.goto(`${WEB}/manage/${demo.event_id}/report`);
await page.getByTestId('report-rate').waitFor();
await sleep(800);
log.hero_motion.report = await heroSettled(page);
await shot(page, '05-report.png', '活动小结（报名 20、到场 18、未到 2、到场率 90%、36 段声音、改进建议）');

const jp = await (await browser.newContext({ viewport: { width: 1440, height: 960 }, locale: 'zh-CN' })).newPage();
await jp.goto(`${WEB}/judge`);
await jp.getByTestId('judge-load-demo').waitFor();
await sleep(1200);
await jp.screenshot({ path: path.join(OUT, 'screens', '06-judge.png') });
await jp.screenshot({ path: path.join(OUT, 'screens', '06-judge-full.png'), fullPage: true });
for (const [name, url] of [['01-plan-full.png', `/manage/${demo.event_id}/plan`], ['04-registrations-full.png', `/manage/${demo.event_id}/registrations`], ['05-report-full.png', `/manage/${demo.event_id}/report`]]) {
  await page.goto(WEB + url);
  await sleep(1500);
  await page.screenshot({ path: path.join(OUT, 'screens', name), fullPage: true });
}
log.console_errors = errors;
fs.writeFileSync(path.join(OUT, 'screenshots.json'), JSON.stringify(log, null, 1));
await browser.close();
console.log(JSON.stringify({ shots: log.shots.map((s) => s.file), console_errors: errors.length }));

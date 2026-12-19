// Export the public static demo snapshot from a REAL local run (no hand-written data).
//
//   node scripts/static-demo/export.mjs            -> .data/static-demo/demo/{index.json, api/*}
//
// 1. Starts the isolated `snapshot` profile (scripts/env.sh: ports 6154/9154/7250-7251, .data/snapshot,
//    .env NOT read -> no model, no keys; PUBLIC_BASE_URL = the static site, so poster QR codes open its
//    demo pages).
// 2. Creates a fictional demo space through the real API and walks it the way the judge demo does:
//    clock -> reminders delivered by the real worker -> fixture check-ins -> event end -> report PDF.
// 3. Opens every page in Chrome and records each successful GET the frontend makes (JSON and files).
//    Mailbox and clock reads are deliberately left out: those stay "run it locally" online.
// 4. Scrubs tokens and local addresses, writes index.json (request key -> file) for the static client.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const require = createRequire(path.join(ROOT, 'frontend', 'package.json'));
const { chromium } = require('playwright-core');
const ORIGIN = process.env.STATIC_DEMO_ORIGIN || 'https://saig-24-culture-events.netlify.app';
const WEB = 'http://127.0.0.1:6154';
const API = 'http://127.0.0.1:9154/api/v1';
const OUT = path.join(ROOT, '.data', 'static-demo', 'demo');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const sh = (...a) => execFileSync('bash', a, { cwd: ROOT, stdio: ['ignore', 'inherit', 'inherit'], timeout: 900000, env: { ...process.env, STATIC_DEMO_ORIGIN: ORIGIN } });

const staticFile = (p) => 'api/' + p.replace(/^\//, '').replace(/[^A-Za-z0-9._-]/g, '_'); // same rule as frontend/src/api/client.ts
const staticKey = (method, p) => { const [a, qs] = p.split('?'); return `${method} ${a}${qs ? '?' + qs.split('&').sort().join('&') : ''}`; };
const EXT = { 'image/png': '.png', 'application/pdf': '.pdf', 'application/zip': '.zip', 'text/csv': '.csv', 'image/svg+xml': '.svg' };
const SKIP = [/\/mailbox$/, /^\/clock$/, /\/demo\/sessions\/[^/]+\/clock$/];

const entries = {};
const frozen = new Set(); // keys recorded while registration was open (public register page) are kept as-is
function scrub(v) {
  if (Array.isArray(v)) return v.map(scrub);
  if (v && typeof v === 'object') {
    const o = {};
    for (const [k, x] of Object.entries(v)) o[k] = /^(token|cancel_token)$/.test(k) && typeof x === 'string' ? 'static-demo' : scrub(x);
    return o;
  }
  if (typeof v === 'string') return v.replace(/(https?:\/\/)?(127\.0\.0\.1|localhost)(:\d+)?/g, '（本地服务）');
  return v;
}
function save(method, p, buf, type, headers = {}) {
  const pathOnly = p.split('?')[0];
  if (SKIP.some((r) => r.test(pathOnly))) return;
  if (frozen.has(staticKey(method, p))) return; // keep the open-registration copy of the public page
  type = (type || 'application/octet-stream').split(';')[0].trim();
  const json = type === 'application/json';
  let file = staticFile(p);
  if (json && !file.endsWith('.json')) file += '.json';
  else if (!json && !/\.[a-z0-9]{2,4}$/i.test(file)) file += EXT[type] || '.bin';
  if (file.length > 140) file = 'api/h_' + crypto.createHash('sha1').update(staticKey(method, p)).digest('hex').slice(0, 20) + path.extname(file);
  const body = json ? Buffer.from(JSON.stringify(scrub(JSON.parse(buf.toString('utf8'))))) : buf;
  fs.mkdirSync(path.join(OUT, 'api'), { recursive: true });
  fs.writeFileSync(path.join(OUT, file), body);
  const e = { file, type };
  if (headers['content-disposition']) e.disposition = headers['content-disposition'];
  if (headers['x-content-sha256']) e.sha256 = headers['x-content-sha256'];
  entries[staticKey(method, p)] = e;
}

let TOKEN = '';
async function api(method, p, body) {
  const r = await fetch(API + p, { method, headers: { 'Content-Type': 'application/json', ...(TOKEN ? { Authorization: `Bearer ${TOKEN}` } : {}) }, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) throw new Error(`${method} ${p} -> ${r.status} ${(await r.text()).slice(0, 200)}`);
  return r;
}
async function until(what, fn, ms = 90000) {
  const t0 = Date.now();
  for (;;) { if (await fn()) return; if (Date.now() - t0 > ms) throw new Error('timeout: ' + what); await sleep(500); }
}

fs.rmSync(path.join(ROOT, '.data', 'static-demo'), { recursive: true, force: true });
sh('scripts/stop.sh', 'snapshot');
fs.rmSync(path.join(ROOT, '.data', 'snapshot'), { recursive: true, force: true });
sh('scripts/start.sh', 'snapshot');
let browser;
try {
  // ---- a real fictional demo space, advanced through the real worker ----
  const created = await api('POST', '/demo/sessions');
  const demo = await created.json();
  save('POST', '/demo/sessions', Buffer.from(JSON.stringify(demo)), 'application/json');
  TOKEN = demo.token;
  const E = demo.event_id, SLUG = demo.slug, D = demo.demo_id;
  if (!demo.register_url.startsWith(ORIGIN)) throw new Error('register_url does not point at the static site: ' + demo.register_url);

  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const pending = [];
  const record = (page) => page.on('response', (r) => {
    const u = new URL(r.url());
    if (u.origin !== WEB || !u.pathname.startsWith('/api/v1/') || r.request().method() !== 'GET' || r.status() !== 200) return;
    pending.push(r.body().then((b) => save('GET', u.pathname.slice('/api/v1'.length) + u.search, b, r.headers()['content-type'], r.headers())).catch(() => {}));
  });
  // public register page while registration is open (fixture: 24 seats, 20 registered, 4 left)
  {
    const pctx = await browser.newContext({ viewport: { width: 456, height: 864 } });
    const pp = await pctx.newPage();
    record(pp);
    await pp.goto(`${WEB}/events/${SLUG}/register`);
    await pp.getByTestId('register-form').waitFor({ timeout: 30000 });
    await pp.waitForLoadState('networkidle').catch(() => {});
    await sleep(600);
    await Promise.all(pending.splice(0));
    for (const k of Object.keys(entries)) if (k.startsWith(`GET /public/events/${SLUG}`)) frozen.add(k);
    await pctx.close();
  }
  await api('POST', `/demo/sessions/${D}/clock`, { preset: 'reminder' });
  await until('reminders delivered', async () => {
    const s = (await (await api('GET', `/events/${E}/notifications`)).json()).stats;
    return s.confirmation.delivered === 20 && s.reminder.delivered === 20;
  });
  await api('POST', `/demo/sessions/${D}/fixture-checkins`);
  await api('POST', `/demo/sessions/${D}/clock`, { preset: 'event_end' });
  const job = await (await api('POST', `/events/${E}/report/pdf`)).json();
  await until('report pdf', async () => (await (await api('GET', `/jobs/${job.id}`)).json()).status === 'succeeded');
  const scan = await api('POST', `/demo/sessions/${D}/scan`);
  save('POST', `/demo/sessions/${D}/scan`, Buffer.from(await scan.arrayBuffer()), 'application/json');
  for (const p of [`/public/events/${SLUG}/poster.png`, `/public/events/${SLUG}/summary.pdf`, '/kit.zip']) {
    const r = await api('GET', p);
    save('GET', p, Buffer.from(await r.arrayBuffer()), r.headers.get('content-type'), { 'content-disposition': r.headers.get('content-disposition') || '' });
  }

  // ---- record what the real frontend reads, page by page ----
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 960 }, acceptDownloads: true });
  await ctx.addInitScript(([t, d]) => { localStorage.setItem('saig24.token', t); localStorage.setItem('saig24.demo', d); }, [TOKEN, JSON.stringify(demo)]);
  const page = await ctx.newPage();
  record(page);
  const visit = async (url, ready) => { await page.goto(WEB + url); if (ready) await ready(); await page.waitForLoadState('networkidle').catch(() => {}); await sleep(600); };
  const tid = (id) => page.getByTestId(id);
  await visit('/', () => page.waitForLoadState('networkidle'));
  await visit(`/manage/${E}/plan`, () => tid('plan-timeline').waitFor());
  for (const name of ['雨天与安全预案', '版本历史']) { await page.getByRole('tab', { name }).click().catch(() => {}); await sleep(500); }
  await visit(`/manage/${E}/materials`, () => tid('poster-img').waitFor({ timeout: 60000 }));
  for (const d of ['download-png', 'download-pdf', 'download-qr']) {
    await tid('download-poster').click().catch(() => {});
    const dl = page.waitForEvent('download', { timeout: 15000 }).catch(() => null);
    await tid(d).click().catch(() => {});
    await dl;
  }
  await visit(`/manage/${E}/registrations`, () => tid('reg-table').waitFor());
  await visit(`/manage/${E}/checkin`);
  await visit(`/manage/${E}/report`, () => tid('report-rate').waitFor());
  await visit('/judge', () => page.locator('section#cases').waitFor());
  await visit(`/events/${SLUG}/summary`);
  await Promise.all(pending);

  const index = { generated_at: new Date().toISOString(), origin: ORIGIN, event_id: E, slug: SLUG,
    note: '由 scripts/static-demo/export.mjs 从本地真实运行导出（虚构演示空间，未调用模型）', entries };
  fs.writeFileSync(path.join(OUT, 'index.json'), JSON.stringify(index, null, 1));
  if (!frozen.size) throw new Error('register page snapshot missing');
  console.log(`snapshot: ${Object.keys(entries).length} requests -> ${OUT}  (event ${E}, slug ${SLUG})`);
} finally {
  if (browser) await browser.close();
  sh('scripts/stop.sh', 'snapshot');
}

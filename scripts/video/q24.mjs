// 第 24 题演示视频（按评委评分表 7 段，目标 4 分钟左右）：
//   1 产品介绍 → 2 本地文件夹 → 3 前后端代码 → 4 Git 与 GitHub → 5 完整产品演示 → 6 突出亮点 → 7 AI 使用与引用
//   node scripts/video/q24.mjs              豆包语音合成 3.0 配音（.env 里 DOUBAO_TTS_*），输出 提交视频/SAIG-24-演示视频.mp4
//   node scripts/video/q24.mjs --preview    系统语音预览，只核对画面和节奏，输出到 提交视频/预览/
// 真实服务端（scripts/start.sh video：独立端口与数据目录）+ 真实 SAIG 模型 + 真实 Chrome 点击；
// 讲到的每个数字、每个状态、每个提交号都在录制时对真实接口 / 数据库核对，不一致就中止，不出片。
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { openStudio, probe, thumbs, sleep, ROOT } from './studio.mjs';
import { createTTS, readEnv } from './tts.mjs';
import { titleSlide } from './slides.mjs';
import { folderPage, codePage, gitPage, listSlide } from './pages.mjs';

const PREVIEW = process.argv.includes('--preview');
const WORK = path.join(os.tmpdir(), 'saig24-video');
const OUT_DIR = path.join(ROOT, '提交视频', PREVIEW ? '预览' : '');
const OUT = path.join(OUT_DIR, PREVIEW ? 'SAIG-24-演示视频-预览（系统语音）.mp4' : 'SAIG-24-演示视频.mp4');
const REPO = 'https://github.com/zhengsuanfa/saig-24-culture-events';
const BRANCH = 'feat/saig-24';
// scripts/env.sh 里的 video 档：和开发（5124/8124）、测试（6124/9124）分开的端口与 .data/video
const BASE = 'http://127.0.0.1:6144', API = BASE.replace('6144', '9144') + '/api/v1', SINK = 'http://127.0.0.1:7249';
const DB = path.join(ROOT, '.data', 'video', 'app.sqlite');
const feRequire = createRequire(path.join(ROOT, 'frontend', 'package.json'));
const jsQR = feRequire('jsqr');
const { PNG } = feRequire('pngjs');

const Q = {
  no: '24', product: '听见黎黄陂路', brandSub: '文化活动策划和报名助手 · 全部数据虚构', brandImg: 'vinyl', sceneImg: 'radio',
  title: '文化活动策划和报名助手', level: 'B', score: 60,
  bg: '小型文化活动多，每次策划、做海报、收报名都要从头来。活动主题自拟一个江岸本地文化活动。',
  reqs: ['输入主题，出策划案、宣传文案、海报', '生成报名表和自动提醒', '活动后出一页小结'],
  criteria: [['策划案可执行', 35], ['报名和提醒跑通', 30], ['海报可用', 20], ['说明完整', 15]],
  red: ['报名信息只用于本活动']
};
const SCORE = { plan: ['策划案可执行', 35], reg: ['报名和提醒跑通', 30], poster: ['海报可用', 20], doc: ['说明完整', 15] };

// 本次演示新拟的江岸本地活动（虚构负责人；不进正式库：建在隔离的演示空间里）
const EV = {
  title: '江风里的朗读会｜汉口江滩冬日诗会', subtitle: '带一首写江的诗，来江边读给风听',
  theme: '在汉口江滩，以长江与码头记忆为题的户外朗读与诗歌分享会，面向市民与亲子家庭',
  start_at: '2027-01-23T14:00:00+08:00', end_at: '2027-01-23T16:00:00+08:00', checkin_time: '13:40',
  location: '汉口江滩公园（江岸区）', meet_point: '江滩三阳路入口观景平台',
  fee_cents: 1000, capacity: 30, budget_cents: 100000, equipment: { 便携音箱: 2, 无线麦克风: 4 },
  owners: ['罗佳', '邓一鸣', '许晨'], registration_deadline: '2027-01-22T20:00:00+08:00'
};
const REMIND_AT = '2027-01-22T14:00:00+08:00';
const ALIAS = '小江', CONTACT = 'xiaojiang@example.invalid';

const checks = [];
function must(cond, what) { checks.push([!!cond, what]); console.log((cond ? '✓ ' : '✗ ') + what); if (!cond) throw new Error('核对失败：' + what); }
const git = (args) => execFileSync('git', args, { cwd: ROOT, encoding: 'utf8', timeout: 30000 }).trim();

// ── 录制前核对：本地最新提交 = GitHub 公开仓库 feat/saig-24（直接问远端，不看本地缓存）──
const headFull = git(['rev-parse', 'HEAD']);
const SHORT = headFull.slice(0, 7);
const remoteFull = (git(['ls-remote', 'origin', `refs/heads/${BRANCH}`]).split(/\s+/)[0] || '').trim();
const SYNCED = !!remoteFull && remoteFull === headFull;
if (!SYNCED) console.warn(`⚠ 远端 ${BRANCH} 还不是本地 HEAD ${SHORT}（Git 段只展示本地记录，不影响录制）`);
const dirty = git(['status', '--porcelain', '--untracked-files=no']);
if (dirty) console.warn('⚠ 工作区有未提交的改动（视频按当前工作区录制）');

// 自动化测试数字取自最近一次全量回归的结果文件（scripts/test-all.sh 写入）
const summary = JSON.parse(fs.readFileSync(path.join(ROOT, 'evidence', 'test-summary.json'), 'utf8'));
const tsum = Object.values(summary).reduce((a, x) => ({ passed: a.passed + (x.passed || 0), failed: a.failed + (x.failed || 0), skipped: a.skipped + (x.skipped || 0), blocked: a.blocked + (x.blocked || 0) }), { passed: 0, failed: 0, skipped: 0, blocked: 0 });
must(tsum.passed >= 100 && !tsum.failed && !tsum.skipped && !tsum.blocked, `最近一次全量回归：自动化 ${tsum.passed} 项通过、0 失败、0 跳过、0 阻塞`);

// 讲稿：{显示|读法}，字幕显示前半，配音读后半
const N = {
  p1: '这是参赛第 24 题：文化活动策划和报名助手。样例活动「听见黎黄陂路」，数据全部虚构；本视频旁白是 AI 合成语音。',
  p2: '小型文化活动每次都要从头策划、做海报、收报名。输入主题，它就出策划案、文案和海报，接着是报名表、自动提醒和一页小结。',
  f1: '这是本地项目目录：前端在 frontend，React 加 TypeScript。',
  f2: '后端在 backend：FastAPI 接口、后台 worker 和模型服务。',
  f3: '评委专页和自动化测试在这几处。',
  f4: '数据库是 SQLite，结构由 Alembic 迁移管理；一条 {start 脚本|start 脚本}启动全部服务。',
  c1: '再看代码。前端关键函数 start：点「开始生成」，经统一的 API 客户端 POST 到后端。',
  c2: '路由校验身份、记录模型调用，建一条后台任务；',
  c3: 'worker 调模型、逐项校验，存为新版本写进 SQLite；前端轮询拿结果，从不直连数据库。',
  g1: '代码用 Git 管理，这是本地 git log，最新提交 {' + SHORT + '|在这里}。',
  g2: '分支是 {' + BRANCH + '|feat saig 24}，每个提交按功能分开写明改动；推送前先做密钥扫描，视频和音频不进仓库。',
  m1: '下面是完整演示：真实后端、真实 SAIG 模型、真实浏览器。新拟一个江岸活动「江风里的朗读会」：1 月 23 日在汉口江滩，30 个名额，每人 10 元，预算 1000 元。',
  r1a: '评分点：策划案可执行。生成策划案，引擎选大模型，状态是「真实可用」。',
  r1b: '模型只拿到活动设置，拿不到任何报名信息。',
  r1b2: '返回的 JSON 在服务端逐项校验：日期、地点、费用、名额和预算必须和活动一致。',
  r1b3: '分组要装得下全部名额，执行节点要落在活动时段内。',
  r1b4: '负责人只能从活动设置的名单里选，预算不能超过上限，第一个节点要和签到时间对上。',
  r1b5x: '不通过就带着问题让模型修一次，仍不通过就明确报错，不会悄悄换成模板。',
  r1b5: '这是真实的后台任务，页面每半秒查一次状态。',
  r1c: '方案生成了，来源标着「模型生成」；执行节点按时间排好，每一项都有负责人。',
  r1d: '往下是准备事项、设备清单、预算，还有雨天和安全预案；自动校验项都打了勾，可执行性仍要人工复核。',
  r1e: '方案可以直接改：补一句再保存，就是第 2 版，旧版本留在版本历史里。',
  r1f: '确认无误，发布活动；发布时自动生成海报和报名二维码。',
  r2p: '先让模型写公众号和朋友圈文案；海报同时在后台按活动数据渲染。',
  r2a: '评分点：海报可用。标题、日期、地点、费用和二维码，都由服务端按活动数据确定性排版，不交给模型。',
  r2c: '海报可以下载 PNG 和 PDF。',
  r2b: '模型写的公众号和朋友圈文案标着「AI 生成」，时间、地点、费用和名额都与活动一致。',
  r3a: '评分点：报名和提醒跑通。扫海报二维码，解出来正是这个活动的报名页。',
  r3b: '报名只收称呼和一个联系方式，写明只用于本次活动，必须勾选同意才能提交。',
  r3c: '报名成功，回执显示还剩 29 个名额。',
  r4a: '回到组织者后台：联系方式脱敏显示，报名确认已由 worker 送达。',
  r4b: '行前提醒在活动前一天 14 点。用演示时钟推到 1 月 22 日 14 点，不改系统时钟，提醒随即送达。',
  r4c: '本地收件器里两封都在；{.invalid|点 invalid} 测试地址只进本机，不会外发。',
  r5a: '活动后出一页小结。基准样例：24 个名额、20 人报名，18 人到场、2 人未到，到场率 90%，两类提醒各送达 20 人，归档声音 36 段。',
  r5b: '系统按数据给出改进建议，可以导出 PDF。',
  r6a: '评分点：说明完整。评委专页放着题目、评分表、红线、服务状态、5 分钟剧本和逐题实测；24-01 方案可执行性标为人工复核，不算自动通过。',
  h1: '亮点：全流程围绕同一个活动；模型输出必须过校验；名额在事务里预留，不超卖、不重复；提醒状态分开可查；报名信息只用于本活动。',
  ai1: '最后是 AI 使用声明：大模型由 SAIG 平台提供，型号见画面；它只在服务端写策划案、文案、海报标语和小结，报名信息不发给模型；海报标题、日期和二维码由代码排版；本视频旁白是豆包语音合成 3.0 生成的 AI 语音。',
  ai2: `本项目在 Claude Code 辅助下开发。最近一次全量回归，自动化 ${tsum.passed} 项通过、0 失败；24-01 待人工复核；真实外部 SMTP 和短信 2 项未授权，仍是阻塞。谢谢评委。`,
};

const env = readEnv();
if (!PREVIEW) {
  const dot = Object.fromEntries(fs.readFileSync(path.join(ROOT, '.env'), 'utf8').split(/\r?\n/).filter((l) => /^[A-Z0-9_]+=/.test(l))
    .map((l) => { const i = l.indexOf('='); return [l.slice(0, i), l.slice(i + 1).trim().replace(/^["']|["']$/g, '')]; }));
  if (!dot.VOLC_TTS_API_KEY) throw new Error('.env 里没有 VOLC_TTS_API_KEY（豆包语音合成 3.0）；预览请加 --preview');
  Object.assign(env, { DOUBAO_TTS_API_KEY: dot.VOLC_TTS_API_KEY, DOUBAO_TTS_API: 'seed3', DOUBAO_TTS_MODEL: 'doubao-seed-tts-3.0', DOUBAO_TTS_VOICE: 'multi_female_kefunvsheng_v3_uranus_bigtts' });
}
const SAIG = { plan: 0, copy: 0 }; // 录制中真实 SAIG 生成调用次数（取自后端记录）
let ttsCalls = 0;
const _fetch = globalThis.fetch;
globalThis.fetch = (u, o) => { if (/volces\.com|bytedance\.com/.test(String(u))) ttsCalls++; return _fetch(u, o); };
const tts = createTTS({ preview: PREVIEW, cacheDir: path.join(WORK, 'tts'), env });
console.log(`配音：${tts.provider}${tts.api ? ' ' + tts.api : ''}（${tts.voice}）`);
const lines = Object.values(N);
const shortest = lines.reduce((a, b) => (String(b).length < String(a).length ? b : a));
await tts.prepare([shortest]); // 先用最短的一句探测，通了再批量（按文本缓存，探测这句不浪费）
console.log(`配音探测通过（请求 ${ttsCalls} 次）`);
await tts.prepare(lines);
console.log(`⏱ 配音合成完成：豆包请求 ${ttsCalls} 次（已缓存的句子不再请求）`);

// ── 启动隔离的 video 档服务（新数据目录：迁移 + 种子 → API、worker、本地收件器、前端生产构建）──
const sh = (...args) => execFileSync('bash', args, { cwd: ROOT, stdio: ['ignore', 'inherit', 'inherit'], timeout: 600000 });
sh('scripts/stop.sh', 'video');
fs.rmSync(path.join(ROOT, '.data', 'video'), { recursive: true, force: true });
sh('scripts/start.sh', 'video');

async function api(p, { t, body, method, raw } = {}) {
  const r = await fetch(API + p, {
    method: method || (body !== undefined ? 'POST' : 'GET'),
    headers: { Accept: 'application/json', ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}), ...(t ? { Authorization: 'Bearer ' + t } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined
  });
  if (raw) { if (!r.ok) throw new Error(`${p} → ${r.status}`); return { buf: Buffer.from(await r.arrayBuffer()), type: r.headers.get('content-type') || '', disp: r.headers.get('content-disposition') || '' }; }
  const d = (r.headers.get('content-type') || '').includes('json') ? await r.json() : await r.text();
  if (!r.ok) throw new Error(`${method || (body !== undefined ? 'POST' : 'GET')} ${p} → ${r.status} ${JSON.stringify(d).slice(0, 300)}`);
  return d;
}
async function until(fn, what, ms = 60000, every = 400) {
  const t0 = Date.now();
  for (;;) { const v = await fn(); if (v) return v; if (Date.now() - t0 > ms) throw new Error('等待超时：' + what); await sleep(every); }
}

const ready = await until(() => api('/ready').catch(() => null), '服务就绪', 60000);
must(ready.checks.database.status === 'ok' && ready.checks.worker.status === 'ok', `服务端就绪：数据库、worker 正常（环境 ${ready.env || 'video'}）`);
const MODEL = ready.checks.llm.model || ''; // the configured SAIG_MODEL, as the server reports it (no name hard-coded here)
must(ready.checks.llm.status === 'ok' && !!MODEL, `服务端已接真实模型：${ready.checks.llm.label}（${MODEL}）`);
must(ready.checks.mailbox.status === 'local', '通知通道是本地收件器（不外发）');

// 演示空间 A：本次新拟的活动；演示空间 B：基准样例活动，提前推进到活动结束，用来看一页小结
const A = await api('/demo/sessions', { body: {} });
const ev0 = await api('/events', { t: A.token, body: EV });
must(ev0.capacity === 30 && ev0.fee_cents === 1000 && ev0.budget_cents === 100000 && ev0.start_at === EV.start_at && /汉口江滩/.test(ev0.location), '新活动：1 月 23 日 14:00 汉口江滩，30 名额，每人 10 元，预算 1000 元');
must(ev0.reminder_due_at === REMIND_AT, `行前提醒时间 = 活动前一天 14:00（${ev0.reminder_due_at}）`);
const B = await api('/demo/sessions', { body: {} });
await api(`/demo/sessions/${B.demo_id}/clock`, { t: B.token, body: { preset: 'reminder' } });
await until(async () => { const s = await api(`/events/${B.event_id}/report`, { t: B.token }); return s.stats.reminders.reminder.delivered === 20 && s.stats.reminders.confirmation.delivered === 20; }, '样例活动两类提醒各送达 20', 90000);
await api(`/demo/sessions/${B.demo_id}/fixture-checkins`, { t: B.token, body: {} });
await api(`/demo/sessions/${B.demo_id}/clock`, { t: B.token, body: { preset: 'event_end' } });
const repB = await api(`/events/${B.event_id}/report`, { t: B.token });
const sB = repB.stats;
must(sB.capacity === 24 && sB.registered === 20 && sB.arrived === 18 && sB.absent === 2 && Math.abs(sB.attendance_rate - 0.9) < 1e-9, '样例小结：名额 24、报名 20、到场 18、未到 2、到场率 90%');
must(sB.reminders.confirmation.delivered === 20 && sB.reminders.reminder.delivered === 20 && sB.sounds.total === 36, '样例小结：两类提醒各送达 20 人，声音 36 段');
must(Array.isArray(repB.suggestions) && repB.suggestions.length > 0, `样例小结：系统建议 ${repB.suggestions.length} 条`);
const pdfJob = await api(`/events/${B.event_id}/report/pdf`, { t: B.token, body: {} });
const pdfDone = await until(async () => { const j = await api(`/jobs/${pdfJob.id}`, { t: B.token }); return ['succeeded', 'failed'].includes(j.status) && j; }, '小结 PDF', 60000);
must(pdfDone.status === 'succeeded', '小结可以导出 PDF（后台任务成功）');
// 小结 PDF 已由上面的任务真实生成；录屏里重新进入小结页即可，不再重复生成

// 前后端代码：按锚点找真实行号（文件改了也不会指错行）
const lineOf = (file, needle, from = 1) => {
  const lines = fs.readFileSync(path.join(ROOT, file), 'utf8').split('\n');
  for (let i = from - 1; i < lines.length; i++) if (lines[i].includes(needle)) return i + 1;
  throw new Error(`${file} 里找不到「${needle}」`);
};
const FE = 'frontend/src/pages/ops/PlanParts.tsx', BE = 'backend/app/services/jobs.py';
const feStart = lineOf(FE, 'const start = async () => {'), feGen = lineOf(FE, 'api.generatePlan(eventId', feStart);
const feWait = lineOf(FE, 'await waitJob(j0.id', feStart), feDone = lineOf(FE, 'onDone(j);', feWait), feEnd = lineOf(FE, '};', feDone);
const beFn = lineOf(BE, 'def _run_plan(job: Job)'), beLlm = lineOf(BE, 'llm.chat_json(llm.plan_messages', beFn);
const beVal = lineOf(BE, 'planner.validate_plan(raw, ev)', beLlm), beSave = lineOf(BE, 'save_revision(db, ev, plan', beVal), beRet = lineOf(BE, '"engine_label": engine_label(rev)', beSave);
const ROUTE = 'backend/app/routers/events.py';
const rtGen = lineOf(ROUTE, 'def generate_plan('), rtJob = lineOf(ROUTE, 'jobsvc.create_job(db, p.space.id, ev.id, "plan.generate"', rtGen);
must(rtJob - rtGen < 12, `后端路由 generate_plan（events.py:${rtGen}）只建后台任务（create_job 在 :${rtJob}）`);

const phoneSlide = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>
html,body{margin:0;width:1920px;height:1080px;overflow:hidden;background:#F5EFE3;font-family:"Noto Sans SC","PingFang SC","Hiragino Sans GB",sans-serif;color:#17403C}
.wrap{position:absolute;inset:0 0 120px 0;display:flex;align-items:center;justify-content:center;gap:110px}
.left{display:flex;flex-direction:column;gap:22px;align-items:center}
.left img{height:600px;border-radius:12px;box-shadow:0 18px 46px rgba(23,64,60,.22);background:#fff}
.scan{width:600px;box-sizing:border-box;background:#fff;border-radius:16px;padding:16px 22px;box-shadow:0 8px 24px rgba(23,64,60,.12);font-size:20px;line-height:1.55;min-height:126px}
.scan b{color:#0F766E}.scan code{display:block;font:17px/1.4 ui-monospace,Menlo,monospace;word-break:break-all;margin:4px 0}.ok{color:#0F766E;font-weight:700}
.phone{width:456px;height:864px;padding:12px;border-radius:46px;background:#1D2826;box-shadow:0 28px 70px rgba(0,0,0,.3)}
.phone iframe{display:block;width:456px;height:864px;border:0;border-radius:34px;background:#fff}
</style></head><body><div class="wrap">
<div class="left"><img id="poster" alt="活动海报"><div class="scan" id="scan"><b>二维码解码</b>：等待扫码…</div></div>
<div class="phone"><iframe id="ph" title="手机报名页 456×864"></iframe></div>
</div><script>
window.setPoster=(u)=>new Promise((r)=>{const i=document.getElementById('poster');i.onload=()=>r(true);i.onerror=()=>r(false);i.src=u;});
window.setPhone=(u)=>new Promise((r)=>{const f=document.getElementById('ph');f.onload=()=>r(true);f.src=u;});
window.setScan=(h)=>{document.getElementById('scan').innerHTML=h;};
</script></body></html>`;

const slides = {
  title: titleSlide(Q),
  folder: folderPage({ root: ROOT, dbPath: DB, dbRel: '.data/video/app.sqlite' }),
  code: codePage({
    root: ROOT, title: '一次「生成策划案」怎么走：前端 → 后端 → 模型 → 数据库',
    chain: [
      { t: '策划页', sub: '点「开始生成」' },
      { t: 'PlanParts.tsx · start()', sub: 'POST /api/v1/events/{id}/plan', pane: 0, lines: [feGen] },
      { t: 'events.py 路由', sub: '鉴权 · 记录模型调用 · 建后台任务', g: 'be' },
      { t: 'worker · _run_plan', sub: 'SAIG 模型 + 结构化校验', pane: 1, lines: [beLlm, beVal] },
      { t: 'SQLite', sub: '存为新版本 Revision', pane: 1, lines: [beSave] },
      { t: '轮询任务', sub: 'GET /api/v1/jobs/{id}', pane: 0, lines: [feWait] }
    ],
    panes: [
      { file: FE, from: feStart, to: feEnd, label: '前端关键函数 start()', sub: '统一 API 客户端发请求 → 轮询后台任务 → 拿到新版本刷新页面', marks: [feGen, feWait, feDone] },
      { file: BE, from: beFn, to: beRet + 1, label: '后端 worker：_run_plan()', sub: '调模型 → 逐项校验 → 不通过明确报错 → 通过就存为新版本', marks: [beLlm, beVal, beSave] }
    ],
    note: '前端不直连数据库：页面只发 HTTP 请求（/api/v1），所有读写都经过后端接口和后台任务'
  }),
  git: gitPage({ root: ROOT, repoUrl: REPO, branch: BRANCH, mascot: 'sidebar-cassette' }),
  phone: phoneSlide,
  highlight: listSlide({
    kicker: '6 · 突出亮点', title: '这一场活动背后的亮点', mascot: 'radio',
    items: [
      ['同一个活动串起全流程', '策划、文案、海报、报名、提醒、签到、小结都挂在同一个 eventId；改时间会要求重新发布，旧提醒作废', '一致性'],
      ['模型输出必须过校验', '日期、地点、费用、名额、预算逐项对照活动设置；不通过带着问题修一次，仍不通过就明确报错', 'SAIG'],
      ['报名不超卖、不重复', '事务内预留名额，同一活动同一联系方式只能有一条有效报名，幂等键防网络重复提交', 'SQLite'],
      ['提醒可靠、状态可查', 'outbox 与报名同一事务写入；worker 去重、重试退避、失败队列；排队 / 提供商接受 / 已送达分开', 'worker'],
      ['红线：报名信息只用于本活动', '只收称呼和一个联系方式、明确同意；名单脱敏，导出要写原因并审计，到期清理；模型拿不到报名信息', '红线']
    ],
    foot: '动效：three.js 声波首屏（无 WebGL 或减少动态效果时自动换成静态图）· 手机报名页轻量涟漪'
  }),
  ai: listSlide({
    kicker: '7 · AI 使用与引用', title: 'AI 使用声明与技术来源', mascot: 'vinyl',
    items: [
      [`大模型 · SAIG ${MODEL}`, '生成策划案、公众号 / 朋友圈文案、海报标语与小结；OpenAI 兼容接口，只在服务端调用，密钥不进前端，不发送任何报名信息', '模型'],
      ['配音 · 豆包语音合成 3.0', '只用于本视频旁白，不接入产品', '语音'],
      ['确定性排版', '海报标题、日期、地点、二维码由 Pillow + qrcode 按活动数据排版，PDF 用 ReportLab；不交给模型', '开源'],
      ['技术来源', 'FastAPI、SQLAlchemy、Alembic、React、Vite、three.js、Playwright；字体 Noto Serif / Sans SC（OFL-1.1）', '开源'],
      ['AI 辅助开发声明', `代码、文档与本视频脚本在 Claude Code（Anthropic）辅助下完成；最近一次全量回归 ${tsum.passed} 项自动化测试通过，另 1 项人工复核`, '声明']
    ],
    foot: '全部数据虚构 · 报名样本只用 .invalid 测试邮箱 · 本地收件器不外发 · 仓库 ' + REPO.replace('https://', '')
  })
};

const st = await openStudio({ base: BASE, workDir: WORK, tts, slides, unframe: [SINK + '/**'], label: 'saig-24' });
const bad = [];
const OWN = [BASE, API.replace('/api/v1', ''), SINK];
const scriptErrors = [];
st.page.on('pageerror', (e) => scriptErrors.push(String(e).slice(0, 200)));
st.page.on('response', (r) => { if (r.status() >= 400 && OWN.some((o) => r.url().startsWith(o)) && !/favicon/.test(r.url())) bad.push(`${r.status()} ${r.url().replace(/token=[^&]+/, 'token=***')}`); });
let ok = false;
const T0 = Date.now();
const lap = (w) => console.log(`  ⏱ ${((Date.now() - T0) / 1000).toFixed(1)}s ${w}`);
try {
  await st.start();
  // ── 1 产品介绍 ──
  await st.chapter('1 · 产品介绍');
  await st.scene('a', '/__video/title.html');
  st.load('b', `/login?token=${A.token}&next=${encodeURIComponent(`/manage/${ev0.id}/plan`)}`); // 运营端在第二块幕布后台先登录（演示空间令牌）
  await st.sayAll([N.p1, N.p2]);

  // ── 2 本地文件夹 ──
  await st.chapter('2 · 本地文件夹：前端、后端、数据库、启动文件');
  const fold = await st.scene('a', '/__video/folder.html');
  await sleep(500);
  const focus = (g) => fold.evaluate((x) => window.focusGroup(x), g);
  await focus('fe'); await st.say(N.f1);
  await focus('be'); await st.say(N.f2);
  await focus('core'); await st.say(N.f3);
  await focus('db'); const sf4 = st.say(N.f4); await sleep(4200); await focus('start'); await sf4;
  await focus(null);

  // ── 3 前后端代码 ──
  await st.chapter('3 · 前后端代码：一次请求怎么走');
  const code = await st.scene('a', '/__video/code.html');
  await sleep(400);
  const step = (i) => code.evaluate((x) => window.step(x), i);
  await step(0); await sleep(500); await step(1); await st.say(N.c1);
  await step(2); await st.say(N.c2);
  await step(3); const sc3 = st.say(N.c3); await sleep(2600); await step(4); await sleep(2400); await step(5); await sleep(1400); await st.ring(code.locator('#note')); await sc3;
  await st.unring();

  // ── 4 Git 与 GitHub ──
  await st.chapter('4 · Git：本地提交记录');
  const gitp = await st.scene('a', '/__video/git.html');
  await sleep(400);
  await st.ring(gitp.locator('#headHash'));
  await st.say(N.g1);
  await st.unring();
  await st.say(N.g2);
  await st.unring();

  // ── 5 完整产品演示 ──
  await st.chapter('5 · 完整演示：新拟一个江岸活动');
  const app = await st.frameOf('b');
  const genEmpty = app.getByTestId('plan-generate-empty');
  await genEmpty.waitFor({ timeout: 30000 });
  await app.waitForFunction(() => { const m = document.querySelector('.motion-wave'); return !m || m.getAttribute('data-motion-reason') !== 'pending'; }, null, { timeout: 15000 });
  await st.fit('b', true);
  await st.show('b');
  const sm1 = st.say(N.m1);
  await sleep(1800);
  await st.zoom({ x: 270, y: 440, w: 950, h: 250 }, { ms: 900 });
  await sm1;
  await st.unzoom(700);

  // 策划案：真实模型生成 → 结构化校验 → 编辑存版本 → 发布
  await st.chapter('5 · 完整演示 · 大模型生成策划案');
  st.score(...SCORE.plan);
  const s1 = st.say(N.r1a);
  await st.click(genEmpty);
  const dlg = app.getByTestId('plan-generate-dialog');
  await dlg.waitFor({ state: 'visible' });
  await st.click(dlg.getByRole('radio', { name: /大模型/ }));
  const llmSt = dlg.getByTestId('llm-status');
  await app.waitForFunction(() => document.querySelector('[data-testid=llm-status]')?.getAttribute('data-status') === 'ok', null, { timeout: 30000 });
  must(/真实可用/.test(await llmSt.innerText()), `生成引擎：大模型 ${MODEL}「真实可用」`);
  await st.ring(llmSt);
  await s1;
  await st.unring();
  await st.click(dlg.getByTestId('plan-generate-start'));
  const tAsk = Date.now();
  const planDone = app.waitForFunction(() => document.querySelector('[data-testid=plan-source]')?.getAttribute('data-source') === 'llm', null, { timeout: 240000 });
  await st.zoom({ x: 660, y: 220, w: 600, h: 640 }, { ms: 900 });
  const isDone = async () => (await app.locator('[data-testid=plan-source][data-source=llm]').count()) > 0;
  for (const line of [N.r1b, N.r1b2, N.r1b3, N.r1b4, N.r1b5x, N.r1b5]) { if (await isDone()) break; await st.say(line); } // 模型还在想就再讲一句，不留空白
  await planDone;
  console.log(`  SAIG 生成策划案用时 ${((Date.now() - tAsk) / 1000).toFixed(1)} 秒`);
  const plan1 = await api(`/events/${ev0.id}/plan`, { t: A.token });
  const r1 = plan1.revision, p1 = r1.plan;
  must(r1.source === 'llm' && r1.no === 1 && r1.model === MODEL, `第 1 版来源：大模型 ${r1.model}`);
  must(r1.llm && r1.llm.prompt_tokens > 0 && r1.llm.completion_tokens > 0, `模型调用 ${r1.llm && r1.llm.calls} 次，token ${r1.llm && r1.llm.prompt_tokens}+${r1.llm && r1.llm.completion_tokens}，修复 ${r1.llm && r1.llm.repairs} 次`);
  must(r1.llm.calls <= 2, '模型调用不超过 2 次（最多修复 1 次）');
  SAIG.plan = r1.llm.calls;
  must(r1.validation.ok && p1.checks.length >= 8 && p1.checks.every((c) => c.ok), `结构化校验 ${p1.checks.length} 项均通过`);
  must(p1.timeline.length >= 4 && p1.timeline.every((t, i, a) => EV.owners.includes(t.owner) && (i === 0 || a[i - 1].time <= t.time)), `执行节点 ${p1.timeline.length} 个，按时间排序，每个都有负责人`);
  must(p1.prep.length > 0 && p1.equipment.length > 0 && p1.budget.items.length > 0 && p1.budget.total_cents <= p1.budget.limit_cents && p1.rain_plan.length > 0 && p1.safety_plan.length > 0, `准备事项 ${p1.prep.length}、设备 ${p1.equipment.length} 项、预算 ¥${p1.budget.total_cents / 100}（上限 ¥${p1.budget.limit_cents / 100}）、雨天预案 ${p1.rain_plan.length}、安全预案 ${p1.safety_plan.length}`);
  await st.unzoom(600);
  const srcTag = app.getByTestId('plan-source');
  const s2 = st.say(N.r1c);
  await st.ring(app.getByTestId('plan-timeline'));
  await sleep(3800);
  await srcTag.scrollIntoViewIfNeeded();
  await sleep(500);
  await st.ring(app.locator('[data-testid=plan-source], [data-testid=llm-trace]').first().locator('..'));
  await s2;
  await st.unring();
  const s3 = st.say(N.r1d);
  await st.click(app.getByRole('tab', { name: '雨天与安全预案' }));
  await sleep(1400);
  const chk = app.getByTestId('plan-checks');
  await chk.scrollIntoViewIfNeeded();
  await sleep(500);
  await st.ring(chk);
  await s3;
  await st.unring();
  // 编辑 → 保存第 2 版
  const s4 = st.say(N.r1e);
  await app.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
  await sleep(500);
  const quick = { pause: 120, after: 250 };
  lap('编辑');
  await st.click(app.getByTestId('plan-edit'), quick);
  const sumBox = app.getByLabel('方案概要');
  await st.click(sumBox, { pause: 100, after: 100 });
  await sumBox.evaluate((e) => { e.focus(); e.setSelectionRange(e.value.length, e.value.length); });
  await sumBox.pressSequentially('江边风大，签到处备暖饮。', { delay: 70 });
  await st.click(app.getByTestId('plan-save'), quick);
  await app.waitForFunction(() => document.querySelector('[data-testid=plan-source]')?.getAttribute('data-source') === 'manual', null, { timeout: 20000 });
  await st.click(app.getByRole('tab', { name: '版本历史' }), quick);
  const plan2 = await api(`/events/${ev0.id}/plan`, { t: A.token });
  must(plan2.revision.no === 2 && plan2.revision.source === 'manual' && plan2.revisions.length === 2 && /签到处备暖饮/.test(plan2.revision.plan.summary), '编辑后保存为第 2 版，第 1 版（模型生成）留在版本历史');
  await sleep(600);
  await st.ring(app.locator('#panel-history'));
  await s4;
  await st.unring();
  // 发布
  const s5 = st.say(N.r1f);
  await app.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
  await sleep(500);
  lap('发布');
  await st.click(app.getByTestId('publish-btn'), quick);
  await st.click(app.getByTestId('publish-confirm-confirm'), quick);
  const evPub = await until(async () => { const e = await api(`/events/${ev0.id}`, { t: A.token }); return e.status === 'published' && e; }, '活动发布', 20000);
  must(evPub.status === 'published' && evPub.published_version === 1, '活动已发布（第 1 版）');
  await s5;

  // 宣传素材：模型写文案（后台任务）与海报渲染（发布时排队的后台任务）同时进行
  await st.chapter('5 · 完整演示 · 海报与宣传文案');
  await st.click(app.getByRole('link', { name: '宣传素材', exact: true }).first(), quick);
  lap('素材页');
  st.score(...SCORE.poster);
  await st.click(app.getByTestId('copy-ai-generate'), quick);
  const tCopy = Date.now();
  const copyDone = app.waitForFunction(() => document.querySelector('[data-testid=copy-source]')?.getAttribute('data-engine') === 'llm', null, { timeout: 240000 });
  const s20 = st.say(N.r2p);
  const posterImg = app.getByTestId('poster-img');
  await posterImg.waitFor({ state: 'visible', timeout: 120000 });
  await app.waitForFunction(() => { const i = document.querySelector('[data-testid=poster-img]'); return i && i.complete && i.naturalWidth > 0; }, null, { timeout: 30000 });
  lap('海报出现');
  // 海报字节核对放在后台跑（PNG 解码二维码、PDF 文字），讲到扫码前等它
  const posterCheck = (async () => {
    const mats = await api(`/events/${ev0.id}/materials`, { t: A.token });
    const pngItem = mats.items.find((i) => i.kind === 'poster_png'), pdfItem = mats.items.find((i) => i.kind === 'poster_pdf');
    must(pngItem && pdfItem && !pngItem.stale && !pdfItem.stale && !mats.stale, '海报 PNG、PDF 已按当前版本生成（未过期）');
    const png = await api(`/events/${ev0.id}/materials/${pngItem.id}/download`, { t: A.token, raw: true });
    const pdf = await api(`/events/${ev0.id}/materials/${pdfItem.id}/download`, { t: A.token, raw: true });
    must(/image\/png/.test(png.type) && png.buf.subarray(1, 4).toString() === 'PNG' && /\.png/.test(decodeURIComponent(png.disp)), `海报 PNG 真实字节 ${(png.buf.length / 1024).toFixed(0)} KB，类型与文件名正确`);
    must(/application\/pdf/.test(pdf.type) && pdf.buf.subarray(0, 5).toString() === '%PDF-' && /\.pdf/.test(decodeURIComponent(pdf.disp)), `海报 PDF 真实字节 ${(pdf.buf.length / 1024).toFixed(0)} KB，类型与文件名正确`);
    const img = PNG.sync.read(png.buf);
    const code = jsQR(new Uint8ClampedArray(img.data), img.width, img.height);
    must(code && code.data === evPub.register_url, `海报二维码（jsQR 解码 PNG 像素）= 报名页 ${code && code.data}`);
    const pdfjs = await import(pathToFileURL(feRequire.resolve('pdfjs-dist/legacy/build/pdf.mjs')).href);
    const pdoc = await pdfjs.getDocument({ data: new Uint8Array(pdf.buf), useSystemFonts: false, standardFontDataUrl: path.join(path.dirname(feRequire.resolve('pdfjs-dist/package.json')), 'standard_fonts') + '/' }).promise;
    let ptext = '';
    for (let i = 1; i <= pdoc.numPages; i++) ptext += (await (await pdoc.getPage(i)).getTextContent()).items.map((x) => x.str).join('');
    const flat = ptext.replace(/\s+/g, '');
    must(['2027.01.23', '14:00', '汉口江滩公园', '30'].every((x) => flat.includes(x)) && /¥10|10元/.test(flat), '海报 PDF 文字：2027.01.23、14:00、汉口江滩公园、¥10、30 人与活动数据一致');
    return code;
  })();
  posterCheck.catch(() => {});
  await s20;
  const pb = await st.sceneBox(posterImg);
  await st.zoom({ x: pb.x - 40, y: pb.y - 20, w: pb.w + 80, h: pb.h + 40 }, { ms: 900 });
  await st.say(N.r2a);
  await st.unzoom(600);
  const s7 = st.say(N.r2c);
  await st.click(app.getByTestId('download-poster'), quick);
  await app.getByTestId('download-png').waitFor({ state: 'visible' });
  await st.ring(app.locator('[data-testid=download-png]').locator('..'));
  await s7;
  await st.unring();
  await app.locator('body').press('Escape');
  await copyDone;
  lap(`文案完成（SAIG ${((Date.now() - tCopy) / 1000).toFixed(1)} 秒）`);
  const mats2 = await api(`/events/${ev0.id}/materials`, { t: A.token });
  const wechat = mats2.copy.wechat || '', moments = mats2.copy.moments || '';
  SAIG.copy = (mats2.copy.llm && mats2.copy.llm.calls) || 1;
  must(mats2.copy.engine === 'llm' && /AI 生成/.test(await app.getByTestId('copy-source').innerText()), '文案来源：大模型，页面标「AI 生成」');
  must(['2027.01.23', '14:00', '汉口江滩公园（江岸区）', '30'].every((x) => wechat.includes(x)) && /¥10|10 ?元/.test(wechat) && wechat.includes(evPub.register_url) && moments.length > 0, '公众号文案含日期、时间、地点、费用、名额和报名链接；朋友圈文案也已生成');
  // 手机报名页在第一块幕布后台先装好
  const phReady = (async () => {
    const f = await st.load('a', '/__video/phone.html');
    await st.fit('a', false);
    const okPoster = await f.evaluate((u) => window.setPoster(u), `/api/v1/public/events/${evPub.slug}/poster.png`);
    await f.evaluate((u) => window.setPhone(u), new URL(evPub.register_url).pathname);
    const mf = await (await f.$('#ph')).contentFrame();
    await mf.getByTestId('register-alias').waitFor({ timeout: 30000 });
    return { f, mf, okPoster };
  })();
  phReady.catch(() => {});
  const s6 = st.say(N.r2b);
  await st.ring(app.getByTestId('materials-copy'));
  await sleep(2600);
  await st.ring(app.getByTestId('copy-source'));
  await s6;
  await st.unring();
  await st.hideCursor();

  // 扫码 → 手机报名
  await st.chapter('5 · 完整演示 · 扫码报名（公众手机页）');
  const { f: ph, mf: m, okPoster } = await phReady;
  must(okPoster, '公开海报图可访问（不需登录）');
  const qr = await posterCheck;
  await st.show('a');
  lap('手机页');
  st.score(...SCORE.reg);
  const s8 = st.say(N.r3a);
  await sleep(1200);
  await ph.evaluate((h) => window.setScan(h), `<b>二维码解码</b>（jsQR 读取海报 PNG 像素）<code>${qr.data}</code><span class="ok">✓ 与手机报名页地址一致</span>`);
  await st.ring(ph.locator('#scan'));
  await s8;
  await st.unring();
  const pub0 = await api(`/public/events/${evPub.slug}`);
  must(pub0.remaining === 30 && pub0.capacity === 30 && pub0.fee_cents === 1000, '公开报名页：名额 30、剩余 30、费用 10 元（公开接口不含名单）');
  must(!JSON.stringify(pub0).includes('@'), '公开活动接口里没有任何联系方式');
  const consent = m.getByTestId('register-consent');
  const consentText = await consent.locator('xpath=ancestor::label[1]').innerText().catch(async () => m.locator('label', { has: consent }).innerText());
  must(/仅用于/.test(consentText), `同意条款写明用途：「${consentText.replace(/\s+/g, '').slice(0, 30)}…」`);
  const s9 = st.say(N.r3b);
  lap('填写报名');
  await st.type(m.getByTestId('register-alias'), ALIAS, { delay: 110 });
  await st.type(m.getByTestId('register-contact'), CONTACT, { delay: 45 });
  await st.click(consent);
  await st.ring(consent.locator('xpath=ancestor::label[1]'));
  await s9;
  await st.unring();
  lap('提交报名');
  await st.click(m.getByTestId('register-submit'), quick);
  await m.getByTestId('register-success').waitFor({ timeout: 20000 });
  lap('报名成功');
  const remainUi = await m.getByTestId('receipt-remaining').innerText();
  const pub1 = await api(`/public/events/${evPub.slug}`);
  must(/29/.test(remainUi) && pub1.remaining === 29, `回执剩余名额 ${remainUi.trim()} = 公开接口剩余 ${pub1.remaining}`);
  await m.getByTestId('receipt-remaining').scrollIntoViewIfNeeded();
  await st.ring(m.getByTestId('receipt-remaining'));
  await st.say(N.r3c);
  await st.unring();

  // 组织者：脱敏名单、确认通知已送达 → 推进演示时钟 → 行前提醒送达
  await st.chapter('5 · 完整演示 · 报名名单与自动提醒');
  lap('名单');
  const regOf = async () => (await api(`/events/${ev0.id}/registrations?page_size=10`, { t: A.token })).items;
  const conf = await until(async () => { const r = await regOf(); return r.length === 1 && r[0].confirmation_status === 'delivered' && r[0]; }, '报名确认送达', 30000);
  must(conf.alias === ALIAS && conf.contact_masked === 'xi***@example.invalid' && !JSON.stringify(conf).includes(CONTACT), `名单显示脱敏联系方式 ${conf.contact_masked}（管理接口也不返回明文）`);
  must(conf.confirmation_status === 'delivered', '报名确认通知：本地收件器回执「已送达」');
  await st.show('b');
  await st.click(app.getByRole('link', { name: '报名管理', exact: true }).first());
  await app.getByTestId('reg-table').getByText(ALIAS).waitFor({ timeout: 15000 });
  const s10 = st.say(N.r4a);
  await sleep(800);
  await st.zoom({ x: 280, y: 160, w: 980, h: 660 }, { ms: 900 });
  await st.ring(app.getByTestId('reg-table').locator('tbody tr').first());
  await s10;
  await st.unring();
  await st.unzoom(600);
  const s11 = st.say(N.r4b);
  await st.ring(app.getByTestId('reminders-panel'));
  await sleep(2600);
  const clk = await api(`/demo/sessions/${A.demo_id}/clock`, { t: A.token, body: { to: REMIND_AT } });
  must(String(JSON.stringify(clk)).includes('2027-01-22T14:00'), `演示时钟推进到 ${REMIND_AT}（只作用于本演示空间，不改系统时钟）`);
  const rem = await until(async () => { const r = await regOf(); return r[0].reminder_status === 'delivered' && r[0]; }, '行前提醒送达', 30000);
  must(rem.reminder_status === 'delivered', '行前提醒：本地收件器回执「已送达」');
  const nt = await api(`/events/${ev0.id}/notifications?page_size=10`, { t: A.token });
  must(nt.stats.confirmation.delivered === 1 && nt.stats.reminder.delivered === 1 && nt.stats.reminder.unique_targets === 1, '提醒统计：确认 1 送达、行前 1 送达，唯一收件目标 1');
  await st.unring();
  await app.goto(`${BASE}/manage/${ev0.id}/registrations`);
  await app.waitForFunction(() => /2027\.01\.22 14:00/.test(document.querySelector('[data-testid=reminders-panel]')?.innerText || ''), null, { timeout: 20000 });
  must(/已送达 1/.test((await app.getByTestId('reminders-panel').innerText()).replace(/\s+/g, ' ')), '自动提醒面板：当前时钟 2027.01.22 14:00，行前提醒已送达 1 条');
  await sleep(600);
  await st.zoom({ x: 1280, y: 300, w: 630, h: 560 }, { ms: 900 });
  await st.ring(app.getByTestId('reminders-panel'));
  await s11;
  await st.unring();
  // 本地收件器（只收本机测试地址）
  const box = await api(`/demo/sessions/${A.demo_id}/mailbox`, { t: A.token });
  const mine = (box.items || box.messages || []).filter((x) => /江风里的朗读会/.test(x.subject || ''));
  must(mine.length === 2 && mine.some((x) => /报名成功/.test(x.subject)) && mine.some((x) => /明天 14:00/.test(x.subject)), `本地收件器：${mine.map((x) => x.subject).join('；')}`);
  await st.scene('c', `${SINK}/?space=${A.demo_id}`, { fit: true });
  const mb = await st.frameOf('c');
  const s12 = st.say(N.r4c);
  await sleep(700);
  await st.zoom({ x: 0, y: 0, w: 1920, h: 460 }, { ms: 900 });
  await st.ring(mb.locator('tr', { hasText: '江风里的朗读会' }).first());
  await sleep(2000);
  await st.ring(mb.locator('tr', { hasText: '江风里的朗读会' }).nth(1));
  await s12;
  await st.unring();
  st.load('b', `/login?token=${B.token}&next=${encodeURIComponent(`/manage/${B.event_id}/report`)}`);

  // 一页小结（基准样例，演示空间 B）
  await st.chapter('5 · 完整演示 · 活动后一页小结');
  lap('小结');
  const rep = await st.frameOf('b');
  await rep.getByTestId('report-rate').waitFor({ timeout: 30000 });
  await sleep(600);
  must(/90/.test(await rep.getByTestId('report-rate').innerText()), '小结页到场率显示 90%');
  await st.fit('b', true);
  await st.show('b');
  const s13 = st.say(N.r5a);
  await sleep(600);
  await st.zoom({ x: 270, y: 500, w: 1640, h: 170 }, { ms: 900 });
  await st.ring(rep.getByTestId('report-rate'));
  await sleep(5200);
  await st.unring();
  await st.unzoom(600);
  await rep.evaluate(() => window.scrollTo({ top: 420, behavior: 'smooth' }));
  await sleep(900);
  await s13;
  st.load('c', '/judge');
  const s14 = st.say(N.r5b);
  await st.ring(rep.getByText('系统建议').first().locator('..').locator('..'));
  await sleep(2400);
  await rep.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' }));
  await sleep(600);
  await st.ring(rep.getByRole('button', { name: /导出 PDF/ }));
  await s14;
  await st.unring();

  // 评委专页
  await st.chapter('5 · 完整演示 · 评委专页 /judge');
  const jg = await st.frameOf('c');
  await jg.getByTestId('judge-status').waitFor({ timeout: 30000 });
  await jg.waitForFunction(() => /真实可用/.test(document.querySelector('[data-testid=judge-status]')?.innerText || ''), null, { timeout: 20000 });
  must(/真实可用/.test(await jg.getByTestId('judge-status').innerText()), '评委页服务状态：大模型「真实可用」');
  await st.fit('c', true);
  await st.show('c');
  st.score(...SCORE.doc);
  const s15 = st.say(N.r6a);
  await sleep(900);
  await st.ring(jg.locator('section[aria-labelledby=j-score]'));
  await sleep(2600);
  await st.ring(jg.getByTestId('judge-redline'));
  await sleep(1800);
  await st.unring();
  await jg.evaluate(() => document.getElementById('cases').scrollIntoView({ behavior: 'smooth', block: 'start' }));
  await sleep(1600);
  await st.ring(jg.getByTestId('judge-run-all'));
  await s15;
  await st.unring();
  await st.hideCursor();

  // ── 6 突出亮点 ──
  await st.chapter('6 · 突出亮点');
  await st.scene('a', '/__video/highlight.html');
  await st.say(N.h1);

  // ── 7 AI 使用与引用 ──
  await st.chapter('7 · AI 使用与引用');
  await st.scene('a', '/__video/ai.html');
  await st.sayAll([N.ai1, N.ai2]);
  await sleep(1000);
  await st.stop();
  if (st.errors.length) console.warn('  控制台错误 ' + st.errors.length + ' 条（含外部网页资源，如 GitHub）：' + st.errors.slice(0, 3).join(' | '));
  // 录完后的整体检查：不通过只记警告并照样出片（主控 15:2x 指示），汇报里逐条列出
  if (scriptErrors.length) console.warn('⚠ 警告：页面脚本异常 ' + scriptErrors.length + ' 条：' + scriptErrors.slice(0, 3).join(' | '));
  else checks.push([true, '录制全程页面没有脚本异常']);
  if (bad.length) console.warn('⚠ 警告：本项目地址的异常请求 ' + bad.length + ' 条：' + bad.slice(0, 5).join(' | '));
  else checks.push([true, '录制全程没有异常请求（4xx/5xx）']);
  ok = true;
} finally {
  if (!ok) { await st.page.screenshot({ path: path.join(WORK, 'fail.png') }).catch(() => {}); console.error('录制中止，现场截图：' + path.join(WORK, 'fail.png') + (bad.length ? '\n异常请求：' + bad.join('\n') : '')); }
  await st.stop().catch(() => {});
  await st.close();
  try { sh('scripts/stop.sh', 'video'); } catch { /* 已停 */ }
}

fs.mkdirSync(OUT_DIR, { recursive: true });
const res = st.compose(OUT);
console.log(probe(WORK, OUT));
const dur = res.cues.length ? res.cues[res.cues.length - 1].t + res.cues[res.cues.length - 1].dur : 0;
if (dur > 240) console.warn(`⚠ 时长 ${dur.toFixed(0)} 秒，超过 4 分钟`);
// 字幕文件和带时间的讲稿
const ts = (s, srt) => { const h = Math.floor(s / 3600), mm = Math.floor(s / 60) % 60, x = s % 60; return srt ? `${String(h).padStart(2, '0')}:${String(mm).padStart(2, '0')}:${x.toFixed(3).padStart(6, '0').replace('.', ',')}` : `${String(mm).padStart(2, '0')}:${String(Math.floor(x)).padStart(2, '0')}`; };
fs.writeFileSync(OUT.replace(/\.mp4$/, '.srt'), res.cues.map((c, i) => `${i + 1}\n${ts(c.t, 1)} --> ${ts(c.t + c.dur, 1)}\n${c.text}\n`).join('\n'));
if (!PREVIEW) {
  fs.writeFileSync(path.join(ROOT, 'docs', '视频讲稿.md'), `# 第 24 题演示视频讲稿\n\n> 由 \`node scripts/video/q24.mjs\` 录制时自动生成（提交 ${SHORT}）；配音：豆包语音合成大模型 3.0（${tts.voice}）。视频是真实服务端 + 真实 SAIG 模型 + 真实 Chrome 的录屏，讲到的数字、状态和提交号都在录制时对真实接口核对过（${checks.length} 项通过）。成片不进仓库（\`提交视频/\` 已忽略）。\n\n| 时间 | 讲解 |\n|---|---|\n` + res.cues.map((c) => `| ${ts(c.t)} | ${c.text} |`).join('\n') + '\n');
}
const marks = []; for (let s = 3; s < dur; s += 10) marks.push(s); marks.push(Math.max(1, dur - 3));
console.log('抽帧：', thumbs(WORK, OUT, path.join(WORK, 'thumbs'), marks).length, '张 →', path.join(WORK, 'thumbs'));
console.log(`完成：${OUT}（时长 ${dur.toFixed(0)} 秒，核对 ${checks.length} 项通过）`);
console.log(`调用次数：豆包语音合成 ${ttsCalls} 次；SAIG 策划案 ${SAIG.plan} 次、文案 ${SAIG.copy} 次（另有 /ready 状态探测）`);

import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { apiAs, createDemo, decodeQr, loginWithToken, pdfText, saveDownload, watchPage } from '../e2e/helpers';

// Browser → this app's backend → SAIG model gateway, on a Jiang'an theme never used elsewhere in the repo:
// 连通测试 → 模型生成策划案 → 编辑 → 存版本 → 发布 → 模型文案 → 海报（PNG 解码二维码 / PDF 文字）→ 手机扫码报名。
const OUT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../evidence/saig-real');
const THEME = {
  title: '江岸老照片里的“汉口之夏”·一元街社区夜话会',
  subtitle: '翻一本旧相册，讲一段老街坊',
  theme: '邀请一元街附近的老街坊带一张 1980–1990 年代的夏夜老照片，围坐讲述竹床阵、冰棒箱与弄堂纳凉的故事；年轻志愿者现场做口述笔记并扫描照片，活动后汇编成社区小册子。',
  start_at: '2027-01-16T18:30:00+08:00',
  end_at: '2027-01-16T20:30:00+08:00',
  checkin_time: '18:10',
  location: '江岸区一元街社区文化活动室',
  meet_point: '活动室门口签到桌',
  fee_cents: 0,
  capacity: 20,
  budget_cents: 80000,
  equipment: { 扫描仪: 2, 录音笔: 3 },
  owners: ['陶悦', '何川', '彭小满'],
  registration_deadline: '2027-01-15T20:00:00+08:00',
};

test('SAIG 真实联调：新主题全链路（浏览器 → 自己后端 → SAIG）', async ({ page, request, browser }, info) => {
  fs.mkdirSync(OUT, { recursive: true });
  const rec: Record<string, unknown> = { ran_at: new Date().toISOString(), base: info.project.use.baseURL, theme: THEME.title };
  const t0 = Date.now();
  const mark = (k: string) => (rec[`t_${k}_s`] = Math.round((Date.now() - t0) / 100) / 10);
  const demo = await createDemo(request);
  const problems = watchPage(page);
  const r = await apiAs(request, demo, 'POST', '/events', THEME);
  expect(r.status()).toBe(201);
  const ev = await r.json();
  rec.event_id = ev.id;

  await page.setViewportSize({ width: 1440, height: 960 });
  await loginWithToken(page, demo, `/manage/${ev.id}/plan`);
  await page.getByTestId('plan-generate-empty').click();
  const dlg = page.getByTestId('plan-generate-dialog');
  await dlg.getByRole('radio', { name: /大模型/ }).check();
  await expect(dlg.getByTestId('llm-status')).toHaveAttribute('data-status', 'ok');
  await expect(dlg.getByTestId('llm-status')).toContainText('真实可用');
  // 1) real round trip: 只回复 SAIG OK
  await dlg.getByTestId('llm-ping').click();
  const ping = dlg.getByTestId('llm-ping-result');
  await expect(ping).toBeVisible({ timeout: 60_000 });
  await expect(ping).toHaveAttribute('data-ok', '1');
  await expect(ping).toContainText('模型回复「SAIG OK」');
  rec.ping = await ping.innerText();
  mark('ping');
  await page.screenshot({ path: `${OUT}/01-ping-saig-ok.png` });

  // 2) model plan (structured JSON + schema/consistency validation + bounded repair)
  await dlg.getByTestId('plan-generate-start').click();
  await expect(dlg).toBeHidden({ timeout: 600_000 }); // <dialog> stays in the DOM, closed
  await expect(page.getByTestId('plan-source')).toHaveAttribute('data-source', 'llm', { timeout: 30_000 });
  await expect(page.getByTestId('plan-source')).toContainText('模型生成');
  await expect(page.getByTestId('llm-trace')).toContainText('AI 生成');
  rec.plan_trace = await page.getByTestId('llm-trace').innerText();
  rec.plan_checks = await page.getByTestId('plan-checks').innerText();
  await expect(page.getByTestId('plan-timeline')).toContainText('18:10');
  mark('plan');
  await page.setViewportSize({ width: 1440, height: 1900 }); // tall viewport instead of fullPage (sticky shell)
  await page.screenshot({ path: `${OUT}/02-plan-model-generated.png` });
  await page.setViewportSize({ width: 1440, height: 960 });

  // 3) edit → save as a new version (source becomes 人工编辑, history keeps the model version)
  await page.getByTestId('plan-edit').click();
  const summary = page.getByLabel('方案概要');
  await summary.fill((await summary.inputValue()) + '（运营复核：增加一名志愿者负责老人座位与饮水）');
  await page.getByTestId('plan-save').click();
  await expect(page.getByTestId('plan-source')).toHaveAttribute('data-source', 'manual');
  await page.getByRole('tab', { name: '版本历史' }).click();
  rec.history = await page.locator('#panel-history').innerText();
  expect(rec.history as string).toContain('模型生成');
  await page.setViewportSize({ width: 1440, height: 1900 });
  await page.screenshot({ path: `${OUT}/03-plan-edited-versions.png` });
  await page.setViewportSize({ width: 1440, height: 960 });

  // 4) publish → materials: model copy (facts checked) + deterministic poster with QR
  await page.getByTestId('publish-btn').click();
  await page.getByTestId('publish-confirm-confirm').click();
  await page.goto(`/manage/${ev.id}/materials`);
  await expect(page.getByTestId('poster-img')).toBeVisible({ timeout: 60_000 });
  await page.getByTestId('copy-ai-generate').click();
  await expect(page.getByTestId('copy-source')).toHaveAttribute('data-engine', 'llm', { timeout: 300_000 });
  await expect(page.getByTestId('copy-source')).toContainText('AI 生成');
  rec.copy_trace = await page.getByTestId('llm-trace').innerText();
  rec.copy_wechat = await page.getByTestId('materials-copy').innerText();
  for (const s of ['2027.01.16', '18:30', THEME.location, '20人', '免费', ev.register_url]) expect(rec.copy_wechat as string).toContain(s);
  mark('copy');
  await page.setViewportSize({ width: 1440, height: 1500 });
  await page.screenshot({ path: `${OUT}/04-materials-ai-copy-poster.png` });
  await page.setViewportSize({ width: 1440, height: 960 });
  const png = await saveDownload(page, async () => { await page.getByTestId('download-poster').click().catch(() => {}); await page.getByTestId('download-png').click(); }, info, 'poster.png');
  const qr = decodeQr(png.path);
  expect(qr).toBe(ev.register_url);
  rec.poster_qr = qr;
  fs.copyFileSync(png.path, `${OUT}/poster.png`);
  const pdf = await saveDownload(page, async () => { await page.getByTestId('download-poster').click().catch(() => {}); await page.getByTestId('download-pdf').click(); }, info, 'poster.pdf');
  const pt = await pdfText(pdf.path);
  for (const s of ['2027.01.16', '免费', '限20人', ev.register_url]) expect(pt.flat).toContain(s);
  fs.copyFileSync(pdf.path, `${OUT}/poster.pdf`);

  // 5) "scan" the decoded QR on a phone viewport and register (local .invalid address → local sink only)
  const phone = await browser.newContext({ viewport: { width: 456, height: 864 }, isMobile: true, hasTouch: true, locale: 'zh-CN' });
  const m = await phone.newPage();
  const mp = watchPage(m);
  await m.goto(qr!);
  await expect(m.getByText('报名信息仅用于', { exact: false }).first()).toBeVisible();
  await m.getByTestId('register-alias').fill('老街坊');
  await m.getByTestId('register-contact').fill('saig-real-run@example.invalid');
  await m.getByTestId('register-consent').check();
  await m.getByTestId('register-submit').click();
  await expect(m.getByTestId('register-success')).toBeVisible();
  await expect(m.getByTestId('receipt-remaining')).toContainText('19');
  rec.receipt = await m.getByTestId('register-success').innerText();
  await m.screenshot({ path: `${OUT}/05-register-from-qr-456.png` });
  await phone.close();
  mark('register');

  rec.browser_problems = [...problems, ...mp];
  fs.writeFileSync(`${OUT}/browser-run.json`, JSON.stringify(rec, null, 1));
  expect(problems).toEqual([]);
  expect(mp).toEqual([]);
});

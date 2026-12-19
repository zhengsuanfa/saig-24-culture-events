import { test, expect } from '@playwright/test';
import { apiAs, createDemo, decodeQr, loginWithToken, pdfText, saveDownload, watchPage } from './helpers';

test.use({ viewport: { width: 1440, height: 960 } });

test('策划 → 宣传素材（下载海报 PNG/PDF，解码二维码）→ 报名管理 → 小结 PDF', async ({ page, request }, info) => {
  const demo = await createDemo(request);
  const problems = watchPage(page);
  await loginWithToken(page, demo, `/manage/${demo.event_id}/plan`);
  await expect(page.getByTestId('plan-timeline')).toContainText('13:40');
  await expect(page.getByTestId('plan-timeline')).toContainText('林青');
  await expect(page.getByTestId('plan-prep')).toBeVisible();
  await expect(page.getByTestId('plan-checks')).toContainText('分组');
  const planPdf = await saveDownload(page, () => page.getByTestId('plan-export').click(), info, 'plan.pdf');
  const pt = await pdfText(planPdf.path);
  expect(pt.flat).toContain('雨天预案');
  expect(pt.flat).toContain('设备清单');

  await page.getByTestId('to-materials').click();
  await expect(page.getByTestId('poster-img')).toBeVisible();
  await expect(page.getByTestId('materials-copy')).toContainText('2026.12.26');
  const png = await saveDownload(page, async () => { await page.getByTestId('download-poster').click().catch(() => {}); await page.getByTestId('download-png').click(); }, info, 'poster.png');
  expect(decodeQr(png.path)).toBe(demo.register_url);
  const pdf = await saveDownload(page, async () => { await page.getByTestId('download-poster').click().catch(() => {}); await page.getByTestId('download-pdf').click(); }, info, 'poster.pdf');
  const t = await pdfText(pdf.path);
  for (const s of ['听见黎黄陂路', '2026.12.2614:00–16:00', '限24人', demo.register_url]) expect(t.flat).toContain(s);

  await page.goto(`/manage/${demo.event_id}/registrations`);
  await expect(page.getByTestId('stat-registered')).toContainText('20');
  await expect(page.getByTestId('stat-remaining')).toContainText('4');
  await expect(page.getByTestId('reg-table')).toContainText('@example.invalid');
  await expect(page.getByTestId('reg-table')).not.toContainText('test01@example.invalid');
  await page.getByTestId('reg-search').fill('访客03');
  await expect(page.getByTestId('reg-table')).toContainText('访客03');
  await page.getByTestId('export-csv').click();
  await page.getByTestId('export-reason').fill('现场签到核对');
  const csv = await saveDownload(page, () => page.getByTestId('export-confirm').click(), info, 'regs.csv');
  const body = (await import('node:fs')).readFileSync(csv.path, 'utf8');
  expect(body).toContain('te***@example.invalid');
  expect(body).not.toContain('test01@example.invalid');

  // check-in through the UI, then fixture check-ins + sounds through the demo API
  await page.getByTestId('go-checkin').click();
  const first = page.locator('[data-testid^="checkin-btn-"]').first();
  await first.click();
  await expect(page.getByTestId('checkin-count')).toContainText('1');
  expect((await apiAs(request, demo, 'POST', `/demo/sessions/${demo.demo_id}/fixture-checkins`)).status()).toBe(200);
  await page.goto(`/manage/${demo.event_id}/report`);
  await expect(page.getByTestId('report-registered')).toContainText('20');
  await expect(page.getByTestId('report-sounds')).toContainText('36');
  const rate = await page.getByTestId('report-rate').innerText();
  expect(rate).toMatch(/9[05]%/);
  const rep = await saveDownload(page, () => page.getByTestId('report-pdf').click(), info, 'summary.pdf');
  const rt = await pdfText(rep.path);
  expect(rt.pages).toBe(1);
  expect(rt.flat).toContain('36');
  expect(rt.flat).not.toContain('test01@example.invalid');
  expect(problems).toEqual([]);
});

test('改期 15:00 → 提示重新发布 → 发布后海报与报名页同步，旧提醒作废', async ({ page, request }, info) => {
  const demo = await createDemo(request);
  const problems = watchPage(page, [/422/]);
  await loginWithToken(page, demo, `/manage/${demo.event_id}/plan`);
  const r = await apiAs(request, demo, 'PATCH', `/events/${demo.event_id}`, { start_at: '2026-12-26T15:00:00+08:00' });
  expect(r.status()).toBe(200);
  await page.reload();
  await expect(page.getByTestId('republish-banner')).toBeVisible();
  await page.getByTestId('republish-btn').click();
  await expect(page.getByTestId('republish-banner')).toHaveCount(0, { timeout: 20000 });
  const pub = await (await request.get(`${process.env.E2E_API || 'http://127.0.0.1:9124'}/api/v1/public/events/${demo.slug}`)).json();
  expect(pub.start_at).toContain('T15:00');
  await page.goto(`/manage/${demo.event_id}/materials`);
  await expect(page.getByTestId('poster-stale')).toHaveCount(0, { timeout: 30000 });
  const pdf = await saveDownload(page, async () => { await page.getByTestId('download-poster').click().catch(() => {}); await page.getByTestId('download-pdf').click(); }, info, 'poster-v2.pdf');
  expect((await pdfText(pdf.path)).flat).toContain('2026.12.2615:00–17:00');
  const n = await (await apiAs(request, demo, 'GET', `/events/${demo.event_id}/notifications?kind=reminder&page_size=200`)).json();
  expect(n.stats.reminder.superseded).toBe(20);
  await page.goto(`/events/${demo.slug}/register`);
  await expect(page.getByTestId('register-time')).toContainText('15:00');
  expect(problems).toEqual([]);
});

test('新活动尚无海报：不显示「海报基于旧版本」；发布后渲染期间也不显示，海报出现后可下载', async ({ page, request }) => {
  const demo = await createDemo(request);
  const problems = watchPage(page);
  const r = await apiAs(request, demo, 'POST', '/events', {
    title: '江滩口琴角', start_at: '2027-01-16T10:00:00+08:00', end_at: '2027-01-16T11:30:00+08:00', location: '汉口江滩公园（江岸区）',
    fee_cents: 0, capacity: 12, budget_cents: 20000, owners: ['周岚'], registration_deadline: '2027-01-15T20:00:00+08:00',
  });
  expect(r.status()).toBe(201);
  const ev = await r.json();
  // 记录页面任何时刻是否出现过「旧版本」横幅（渲染很快，只看最终状态会漏掉中间态）
  await page.addInitScript(() => {
    (window as any).__staleSeen = false;
    new MutationObserver(() => {
      if (document.querySelector('[data-testid=poster-stale]')) (window as any).__staleSeen = true;
    }).observe(document, { subtree: true, childList: true });
  });
  await loginWithToken(page, demo, `/manage/${ev.id}/materials`);
  await expect(page.getByText('尚未生成海报')).toBeVisible();
  await expect(page.getByTestId('poster-stale')).toHaveCount(0);
  const job = await (await apiAs(request, demo, 'POST', `/events/${ev.id}/plan`, { engine: 'rules' })).json();
  await expect.poll(async () => (await (await apiAs(request, demo, 'GET', `/jobs/${job.id}`)).json()).status, { timeout: 30000 }).toBe('succeeded');
  expect((await apiAs(request, demo, 'POST', `/events/${ev.id}/publish`)).status()).toBe(200);
  await page.reload();
  await expect(page.getByTestId('poster-img')).toBeVisible({ timeout: 60000 });
  await expect(page.getByTestId('poster-pending')).toHaveCount(0);
  expect(await page.evaluate(() => (window as any).__staleSeen)).toBe(false);
  await page.getByTestId('download-poster').click();
  await expect(page.getByTestId('download-png')).toBeEnabled();
  expect(problems).toEqual([]);
});

test('未登录访问管理页跳转登录；越权活动显示无权限', async ({ page, request }) => {
  const a = await createDemo(request);
  const b = await createDemo(request);
  await page.goto(`/manage/${a.event_id}/registrations`);
  await expect(page).toHaveURL(/\/login/);
  await loginWithToken(page, b, `/manage/${b.event_id}/plan`);
  await page.goto(`/manage/${a.event_id}/registrations`);
  await expect(page.getByText(/不存在|无权|404/).first()).toBeVisible();
  await expect(page.locator('body')).not.toContainText('访客01');
});

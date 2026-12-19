import { test, expect } from '@playwright/test';
import { decodeQr, pdfText, saveDownload, watchPage, noHorizontalOverflow } from './helpers';

test.use({ viewport: { width: 1440, height: 960 } });

test('评委页：首屏信息 → 8 个演示动作逐个真实执行', async ({ page }, info) => {
  const problems = watchPage(page);
  await page.goto('/judge');
  await expect(page.getByText('#24').first()).toBeVisible();
  await expect(page.getByText('报名信息只用于本活动').first()).toBeVisible();
  await expect(page.getByText('示例分不是老师打分').first()).toBeVisible();
  await expect(page.getByRole('link', { name: /进入产品/ }).first()).toBeVisible();
  await expect(page.getByText(/开始 5 分钟演示/).first()).toBeVisible();
  await expect(page.getByText(/下载测试材料/).first()).toBeVisible();

  await page.getByTestId('judge-load-demo').click();
  await expect(page.getByTestId('demo-id')).toHaveText(/demo_/, { timeout: 30000 });

  await page.getByTestId('judge-poster').click();
  await expect(page.getByTestId('judge-poster-img')).toBeVisible();
  const posterOk = await page.getByTestId('judge-poster-img').evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 1000);
  expect(posterOk).toBe(true);

  await page.getByTestId('judge-scan').click();
  await expect(page.getByTestId('judge-scan-result')).toContainText('一致');
  await expect(page.getByTestId('judge-scan-result')).toContainText('/register');

  const [reg] = await Promise.all([page.context().waitForEvent('page'), page.getByTestId('judge-register').click()]);
  await reg.waitForLoadState();
  await expect(reg.getByTestId('remaining-seats')).toContainText('4');
  await reg.getByTestId('register-alias').fill('评委试报');
  await reg.getByTestId('register-contact').fill('judge-try@example.invalid');
  await reg.getByTestId('register-consent').check();
  await reg.getByTestId('register-submit').click();
  await expect(reg.getByTestId('register-success')).toBeVisible();
  await reg.close();

  await page.getByTestId('judge-clock-reminder').click();
  await expect(page.getByTestId('judge-clock-result')).toContainText('12-25');
  // worker delivers the due reminders; poll the mailbox action until 21 reminders + 21 confirmations
  await expect(async () => {
    await page.getByTestId('judge-mailbox').click();
    await expect(page.getByTestId('judge-mailbox-result')).toContainText('共 42 封', { timeout: 3000 });
  }).toPass({ timeout: 60000 });
  await expect(page.getByTestId('judge-mailbox-result')).toContainText('本地收件器');
  await expect(page.getByTestId('judge-mailbox-result')).not.toContainText('judge-try@example.invalid');

  await page.getByTestId('judge-checkin').click();
  await expect(page.getByTestId('judge-checkin-result')).toContainText('18');
  await expect(page.getByTestId('judge-checkin-result')).toContainText('36');

  await page.getByTestId('judge-export-report').click();
  await expect(page.getByText(/sha256/).last()).toBeVisible({ timeout: 40000 });
  expect(problems).toEqual([]);
});

test('评委页：单题实测与批量重测，输入/原始结果/预期/判定分开；导出 JSON', async ({ page }) => {
  test.setTimeout(240_000);
  const problems = watchPage(page);
  await page.goto('/judge');
  await page.getByTestId('judge-load-demo').click();
  await expect(page.getByTestId('demo-id')).toHaveText(/demo_/, { timeout: 30000 });
  await expect(page.getByTestId('judge-cases')).toContainText('24-08');
  await page.getByTestId('judge-run-24-03').click();
  await expect(page.getByTestId('judge-verdict-24-03')).toHaveAttribute('data-verdict', 'pass', { timeout: 90000 });
  await page.getByTestId('judge-run-24-01').click();
  await expect(page.getByTestId('judge-verdict-24-01')).toHaveAttribute('data-verdict', /manual|pass/, { timeout: 90000 });
  // 24-01 needs human review — must never be shown as automatic pass
  await expect(page.getByTestId('judge-verdict-24-01')).not.toHaveAttribute('data-verdict', 'pass');
  const exp = page.getByTestId('judge-export-json');
  await expect(exp).toBeVisible();
  const href = await exp.getAttribute('href');
  const r = await page.request.get(new URL(href!, page.url()).toString());
  expect(r.status()).toBe(200);
  const body = await r.json();
  expect(JSON.stringify(body)).toContain('示例分不是老师打分');
  expect(problems).toEqual([]);
});

test('评委页 390 / 320 宽度无横向溢出', async ({ page }) => {
  for (const w of [390, 320]) {
    await page.setViewportSize({ width: w, height: 800 });
    await page.goto('/judge');
    await expect(page.getByTestId('judge-load-demo')).toBeVisible();
    await noHorizontalOverflow(page);
  }
});

test('评委页重置只清本次演示（需确认）', async ({ page }) => {
  await page.goto('/judge');
  await page.getByTestId('judge-load-demo').click();
  await expect(page.getByTestId('demo-id')).toHaveText(/demo_/, { timeout: 30000 });
  const id = (await page.getByTestId('demo-id').innerText()).trim();
  await page.getByTestId('judge-reset-demo').click();
  await expect(page.getByTestId('judge-reset-confirm')).toBeVisible();
  await page.getByTestId('judge-reset-confirm-confirm').click();
  await expect(page.getByTestId('demo-counts')).toContainText('20', { timeout: 30000 });
  await expect(page.getByTestId('demo-id')).toHaveText(id);
});

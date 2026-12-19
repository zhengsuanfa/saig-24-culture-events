import { test, expect } from '@playwright/test';
import { createDemo, watchPage, noHorizontalOverflow } from './helpers';

test.describe('公众手机报名 /events/:slug/register', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('同意校验 → 报名成功回执 → 重复被拒 → 取消 → 重新报名', async ({ page, request }) => {
    const demo = await createDemo(request);
    const problems = watchPage(page, [/409|422/, /Failed to load resource/]);
    await page.goto(`/events/${demo.slug}/register`);
    await expect(page.getByTestId('remaining-seats')).toContainText('4');
    await expect(page.getByText('报名信息仅用于', { exact: false }).first()).toBeVisible();
    await noHorizontalOverflow(page);

    // touch target ≥ 44px on the primary action
    const box = await page.getByTestId('register-submit').boundingBox();
    expect(box && box.height).toBeGreaterThanOrEqual(44);
    await page.getByTestId('register-alias').fill('手机测试者');
    await page.getByTestId('register-contact').fill('mobile-e2e@example.invalid');
    await page.getByTestId('register-submit').click();
    // without explicit consent nothing is created
    await expect(page.getByTestId('register-error').or(page.getByText(/勾选|同意/).first())).toBeVisible();
    await expect(page.getByTestId('register-success')).toHaveCount(0);

    await page.getByTestId('register-consent').check();
    await page.getByTestId('register-submit').click();
    await expect(page.getByTestId('register-success')).toBeVisible();
    await expect(page.getByTestId('receipt-code')).toHaveText(/[A-Z0-9]{6}/);
    await expect(page.getByTestId('receipt-remaining')).toContainText('3');
    await expect(page.getByTestId('register-success')).toContainText('mo***@example.invalid');

    // cancel and register again
    page.once('dialog', (d) => d.accept());
    await page.getByTestId('cancel-registration').click();
    const confirmBtn = page.getByRole('button', { name: /确认取消/ });
    if (await confirmBtn.isVisible().catch(() => false)) await confirmBtn.click();
    await expect(page.getByTestId('register-cancelled')).toBeVisible();
    await page.getByTestId('register-again').click();
    await page.getByTestId('register-alias').fill('手机测试者');
    await page.getByTestId('register-contact').fill('mobile-e2e@example.invalid');
    await page.getByTestId('register-consent').check();
    await page.getByTestId('register-submit').click();
    await expect(page.getByTestId('register-success')).toBeVisible();

    // same contact (different case) in a fresh page → duplicate rejected
    const p2 = await page.context().newPage();
    await p2.goto(`/events/${demo.slug}/register`);
    await p2.getByTestId('register-alias').fill('又是我');
    await p2.getByTestId('register-contact').fill('MOBILE-E2E@example.invalid');
    await p2.getByTestId('register-consent').check();
    await p2.getByTestId('register-submit').click();
    await expect(p2.getByTestId('register-error')).toContainText(/已报名/);
    expect(problems).toEqual([]);
  });

  test('满员与 320px 宽度可用', async ({ page, request }) => {
    const demo = await createDemo(request);
    await page.setViewportSize({ width: 320, height: 640 });
    await page.goto(`/events/${demo.slug}/register`);
    await noHorizontalOverflow(page);
    for (let i = 0; i < 4; i++) {
      const r = await request.post(`${process.env.E2E_API || 'http://127.0.0.1:9124'}/api/v1/public/events/${demo.slug}/registrations`, {
        data: { alias: `占位${i}`, contact: `fill${i}@example.invalid`, consent: true, remind: true }, headers: { 'Idempotency-Key': `fill-${demo.slug}-${i}` } });
      expect(r.status()).toBe(201);
    }
    await page.reload();
    await expect(page.getByTestId('remaining-seats')).toContainText('0');
    await expect(page.getByTestId('register-closed').or(page.getByText('名额已满').first())).toBeVisible();
    // full: no submit control is offered at all
    await expect(page.getByTestId('register-submit')).toHaveCount(0);
  });
});

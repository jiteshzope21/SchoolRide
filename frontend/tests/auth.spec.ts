import { expect, test } from '@playwright/test';
import { attachBrowserMonitor } from './helpers/browser-monitor';
import { loadSeedState, loginAsRole } from './helpers/auth';

test.describe('Authentication & Role-Based Security UI', () => {
  test('unauthenticated users are redirected from protected routes', async ({ page }) => {
    const mon = attachBrowserMonitor(page);
    await page.goto('/admin');
    await expect(page).toHaveURL('/');

    await page.goto('/parent');
    await expect(page).toHaveURL('/');

    await page.goto('/driver');
    await expect(page).toHaveURL('/');
    expect(mon.pageErrors).toEqual([]);
  });

  test('invalid login shows error without leaking secrets', async ({ page }) => {
    const mon = attachBrowserMonitor(page, ['WrongPass123!']);
    await loginAsRole(page, '/login/parent', '+919000000000', 'WrongPass123!');
    await expect(page.getByText(/Invalid credentials/i)).toBeVisible();
    expect(mon.pageErrors).toEqual([]);
    expect(mon.failedApiRequests).toEqual([]);
  });

  test('parent and driver cannot access admin routes and logout works', async ({ page }) => {
    const seed = loadSeedState();
    const mon = attachBrowserMonitor(page, [seed.parent.password, seed.driver.password]);

    // Parent blocked from /admin
    await loginAsRole(page, '/login/parent', seed.parent.mobile, seed.parent.password);
    await expect(page).toHaveURL('/parent');
    await page.goto('/admin');
    await expect(page).toHaveURL('/parent');
    await page.getByRole('button', { name: /Logout/i }).click();
    await expect(page).toHaveURL('/');

    // Driver blocked from /admin
    await loginAsRole(page, '/login/driver', seed.driver.mobile, seed.driver.password);
    await expect(page).toHaveURL('/driver');
    await page.goto('/admin');
    await expect(page).toHaveURL('/driver');
    await page.getByRole('button', { name: /Logout/i }).click();
    await expect(page).toHaveURL('/');

    await page.screenshot({ path: 'test-results/screenshots/auth-landing.png', fullPage: true });
    expect(mon.consoleErrors).toEqual([]);
    expect(mon.pageErrors).toEqual([]);
    expect(mon.failedApiRequests).toEqual([]);
  });
});

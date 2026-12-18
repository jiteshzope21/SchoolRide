import { expect, test } from '@playwright/test';
import { attachBrowserMonitor } from './helpers/browser-monitor';
import { loadSeedState, loginAsRole } from './helpers/auth';

test.describe('Admin Emergency Management UI', () => {
  test('admin acknowledges, adds note, and closes test SOS incident', async ({ page }) => {
    const seed = loadSeedState();
    const mon = attachBrowserMonitor(page, [seed.admin.password]);
    await loginAsRole(page, '/login/admin', seed.admin.email, seed.admin.password);
    await expect(page).toHaveURL(/\/admin/);

    await page.getByRole('link', { name: /Emergencies & SOS/i }).click();
    await expect(page).toHaveURL(/\/admin\/emergencies/);
    await expect(page.getByText(`PW Seeded SOS ${seed.run_id}`)).toBeVisible();

    // Acknowledge
    await page.getByRole('button', { name: 'Acknowledge' }).first().click();
    await expect(page.locator('span', { hasText: 'ACKNOWLEDGED' }).first()).toBeVisible();

    // Manage -> Add note -> Close
    await page.getByRole('button', { name: 'Manage' }).first().click();
    await page.getByLabel('Incident Status').selectOption('CLOSED');
    await page.locator('textarea').nth(0).fill('Admin verified incident in Playwright');
    await page.locator('textarea').nth(1).fill('Closed cleanly');
    await page.getByRole('button', { name: /Update Incident/i }).click();

    await expect(page.locator('span', { hasText: 'CLOSED' }).first()).toBeVisible();
    await page.screenshot({ path: 'test-results/screenshots/admin-emergencies.png', fullPage: true });
    expect(mon.consoleErrors).toEqual([]);
    expect(mon.pageErrors).toEqual([]);
    expect(mon.failedApiRequests).toEqual([]);
  });
});

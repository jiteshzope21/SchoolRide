import { expect, test } from '@playwright/test';
import { attachBrowserMonitor } from './helpers/browser-monitor';
import { loadSeedState, loginAsRole } from './helpers/auth';

test.describe('Admin Notifications UI', () => {
  test('admin views notification list and marks all read', async ({ page }) => {
    const seed = loadSeedState();
    const mon = attachBrowserMonitor(page, [seed.admin.password]);

    await loginAsRole(page, '/login/admin', seed.admin.email, seed.admin.password);
    await expect(page).toHaveURL(/\/admin/);

    await page.getByRole('link', { name: 'Notifications' }).click();
    await expect(page).toHaveURL(/\/admin\/notifications/);
    await expect(page.getByText(`PW Alert ${seed.run_id}`)).toBeVisible();

    await page.getByRole('button', { name: /Mark All Read/i }).click();
    await expect(page.getByText('All notifications marked read')).toBeVisible();

    await page.screenshot({ path: 'test-results/screenshots/admin-notifications.png', fullPage: true });
    expect(mon.consoleErrors).toEqual([]);
    expect(mon.pageErrors).toEqual([]);
    expect(mon.failedApiRequests).toEqual([]);
  });
});

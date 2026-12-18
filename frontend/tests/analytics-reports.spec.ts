import fs from 'fs';
import { expect, test } from '@playwright/test';
import { attachBrowserMonitor } from './helpers/browser-monitor';
import { loadSeedState, loginAsRole } from './helpers/auth';

test.describe('Admin Analytics & CSV Reports UI', () => {
  test('admin views overview metrics, tables, empty date filter, and exports valid CSV', async ({ page }) => {
    const seed = loadSeedState();
    const mon = attachBrowserMonitor(page, [seed.admin.password]);

    await loginAsRole(page, '/login/admin', seed.admin.email, seed.admin.password);
    await expect(page).toHaveURL(/\/admin/);

    await page.getByRole('link', { name: /Analytics & Reports/i }).click();
    await expect(page).toHaveURL(/\/admin\/daily-logs/);

    await expect(page.getByText('Trips (Completed / Total)')).toBeVisible();
    await expect(page.getByText('Vehicle Utilization')).toBeVisible();
    await expect(page.getByText('Route Performance')).toBeVisible();
    await expect(page.getByText(seed.vehicle_reg)).toBeVisible();

    // CSV export download & content verification
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('button', { name: /Export TRIPS CSV/i }).click(),
    ]);
    const downloadPath = await download.path();
    expect(downloadPath).toBeTruthy();
    const csvText = fs.readFileSync(downloadPath!, 'utf-8');
    expect(csvText).toContain('Date,Start Time,Trip Type,Status');

    // Empty date range check (year 2000)
    const dateInputs = page.locator('input[type="date"]');
    await dateInputs.nth(0).fill('2000-01-01');
    await dateInputs.nth(1).fill('2000-01-02');
    await expect(page.getByText('0 / 0').first()).toBeVisible();

    await page.screenshot({ path: 'test-results/screenshots/admin-analytics.png', fullPage: true });
    expect(mon.consoleErrors).toEqual([]);
    expect(mon.pageErrors).toEqual([]);
    expect(mon.failedApiRequests).toEqual([]);
  });
});

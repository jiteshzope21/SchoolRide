import { expect, test } from '@playwright/test';
import { attachBrowserMonitor } from './helpers/browser-monitor';
import { loadSeedState, loginAsRole } from './helpers/auth';

test.describe('Driver Portal Trip, Attendance & SOS UI', () => {
  test('driver views trip, marks boarding/drop-off, pauses/resumes, and raises SOS', async ({ page }) => {
    const seed = loadSeedState();
    const mon = attachBrowserMonitor(page, [seed.driver.password]);

    await loginAsRole(page, '/login/driver', seed.driver.mobile, seed.driver.password);
    await expect(page).toHaveURL(/\/driver/);

    await expect(page.getByText(seed.vehicle_reg)).toBeVisible();
    await expect(page.getByRole('heading', { name: seed.route_name })).toBeVisible();
    await expect(page.getByText('IN_PROGRESS').first()).toBeVisible();

    // Attendance tab: mark Child 1 Boarded, then Confirm Drop-Off
    await page.getByRole('button', { name: 'Roster' }).click();
    await expect(page.getByText(seed.parent.child1_name)).toBeVisible();
    await page.getByRole('button', { name: 'Boarded' }).first().click();
    await expect(page.getByText('BOARDED').first()).toBeVisible();
    await page.getByRole('button', { name: /Confirm Drop-Off/i }).first().click();
    await expect(page.getByText('DROPPED_OFF').first()).toBeVisible();

    // Route tab renders Leaflet map
    await page.getByRole('button', { name: 'Route' }).click();
    await expect(page.locator('.leaflet-container')).toBeVisible();

    // Trip tab: Pause -> Resume -> Raise Emergency SOS
    await page.getByRole('button', { name: 'Trip' }).click();
    await page.getByRole('button', { name: /Pause/i }).click();
    await expect(page.getByText('PAUSED').first()).toBeVisible();
    await page.getByRole('button', { name: /Resume Trip/i }).click();
    await expect(page.getByText('IN_PROGRESS').first()).toBeVisible();

    await page.getByRole('button', { name: /Emergency SOS/i }).click();
    await page.getByPlaceholder('Brief details...').fill('PW Driver SOS Test');
    await page.getByRole('button', { name: /Confirm SOS/i }).click();
    await expect(page.getByText(/Emergency SOS \(OPEN\)/i)).toBeVisible();

    await page.screenshot({ path: 'test-results/screenshots/driver-portal.png', fullPage: true });
    expect(mon.consoleErrors).toEqual([]);
    expect(mon.pageErrors).toEqual([]);
    expect(mon.failedApiRequests).toEqual([]);
  });
});

import { expect, test } from '@playwright/test';
import { attachBrowserMonitor } from './helpers/browser-monitor';
import { loadSeedState, loginAsRole } from './helpers/auth';

test.describe('Parent Portal Live Tracking UI', () => {
  test('parent views multiple children, live map, ETA, notifications, and submits concern', async ({ page, request }) => {
    const seed = loadSeedState();
    const mon = attachBrowserMonitor(page, [seed.parent.password]);

    await loginAsRole(page, '/login/parent', seed.parent.mobile, seed.parent.password);
    await expect(page).toHaveURL(/\/parent/);

    // Verify both linked children appear in selector and can be switched
    await expect(page.getByRole('button', { name: seed.parent.child1_name })).toBeVisible();
    await expect(page.getByRole('button', { name: seed.parent.child2_name })).toBeVisible();
    await page.getByRole('button', { name: seed.parent.child2_name }).click();
    await expect(page.getByRole('heading', { name: seed.parent.child2_name })).toBeVisible();
    await page.getByRole('button', { name: seed.parent.child1_name }).click();

    // Verify vehicle, driver, trip status, ETA, morning/afternoon stops, and Leaflet map
    await expect(page.getByText(seed.vehicle_reg)).toBeVisible();
    await expect(page.getByText(seed.driver.name)).toBeVisible();
    await expect(page.getByText('IN_PROGRESS')).toBeVisible();
    await expect(page.getByText('Morning Pickup').first()).toBeVisible();
    await expect(page.getByText('Afternoon Drop-off').first()).toBeVisible();
    await expect(page.locator('.leaflet-container')).toBeVisible();

    // Open NotificationBell and mark unread notification read
    await page.getByRole('button', { name: 'Notifications' }).click();
    await expect(page.getByText(`PW Bus Approaching ${seed.run_id}`)).toBeVisible();
    await page.getByRole('button', { name: /Mark all read/i }).click();
    await page.getByRole('button', { name: 'Notifications' }).click();

    // Submit Emergency Concern
    await page.getByRole('button', { name: /Report Concern/i }).click();
    await page.getByPlaceholder('Describe your concern...').fill('PW UI Test Concern');
    await page.getByRole('button', { name: /Submit Concern/i }).click();
    await expect(page.getByText('PW UI Test Concern')).toBeVisible();

    // Verify Parent cannot access unrelated student via API (401/403) using request context
    const idorRes = await request.get(`http://localhost:8000/api/v1/parent/children/${seed.parent.unrelated_student_id}/live-tracking`);
    expect([401, 403]).toContain(idorRes.status());

    await page.screenshot({ path: 'test-results/screenshots/parent-portal.png', fullPage: true });
    expect(mon.consoleErrors).toEqual([]);
    expect(mon.pageErrors).toEqual([]);
    expect(mon.failedApiRequests).toEqual([]);
  });
});

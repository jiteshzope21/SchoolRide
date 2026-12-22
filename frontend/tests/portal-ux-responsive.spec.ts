import { expect, test } from '@playwright/test';
import { attachBrowserMonitor } from './helpers/browser-monitor';
import { loadSeedState, loginAsRole } from './helpers/auth';

test.describe('Parent & Driver Portal Responsive & UX Workflows', () => {
  for (const vp of [
    { name: 'mobile-360', width: 360, height: 800 },
    { name: 'mobile-390', width: 390, height: 844 },
    { name: 'mobile-430', width: 430, height: 932 },
    { name: 'tablet-768', width: 768, height: 1024 },
    { name: 'desktop-1280', width: 1280, height: 800 },
  ]) {
    test(`parent portal renders cleanly with zero overflow at ${vp.name}`, async ({ page }) => {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      const seed = loadSeedState();
      const mon = attachBrowserMonitor(page, [seed.parent.password]);

      await loginAsRole(page, '/login/parent', seed.parent.mobile, seed.parent.password);
      await expect(page).toHaveURL(/\/parent/);
      await expect(page.getByRole('heading', { name: seed.parent.child1_name })).toBeVisible();

      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
      expect(overflow).toBe(false);

      // Navigate to Live Map and Alerts tabs
      await page.getByRole('button', { name: /Live Map/i }).click();
      await expect(page.locator('.leaflet-container')).toBeVisible();
      await page.getByRole('button', { name: /Recenter map/i }).click();

      await page.getByRole('button', { name: /Alerts/i }).click();
      await expect(page.getByRole('heading', { name: /Child & Trip Alerts/i })).toBeVisible();

      expect(mon.consoleErrors).toEqual([]);
      expect(mon.pageErrors).toEqual([]);
      expect(mon.failedApiRequests).toEqual([]);
    });
  }

  test('driver portal mobile workflow (390px) & issue reporting', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const seed = loadSeedState();
    const mon = attachBrowserMonitor(page, [seed.driver.password]);

    await loginAsRole(page, '/login/driver', seed.driver.mobile, seed.driver.password);
    await expect(page).toHaveURL(/\/driver/);
    await expect(page.getByText(seed.vehicle_reg)).toBeVisible();

    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
    expect(overflow).toBe(false);

    // Issues tab -> Report Operational Issue
    await page.getByRole('button', { name: 'Issues' }).click();
    await page.getByRole('button', { name: /Report Operational Issue/i }).click();
    await page.getByPlaceholder('Describe the delay or issue...').fill('PW Mobile Traffic Delay');
    await page.getByRole('button', { name: /Submit Issue/i }).click();
    await expect(page.getByText('PW Mobile Traffic Delay')).toBeVisible();

    expect(mon.consoleErrors).toEqual([]);
    expect(mon.pageErrors).toEqual([]);
    expect(mon.failedApiRequests).toEqual([]);
  });
});

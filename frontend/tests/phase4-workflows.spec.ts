import { expect, test } from '@playwright/test';
import { attachBrowserMonitor } from './helpers/browser-monitor';
import { loadSeedState, loginAsRole } from './helpers/auth';

test.describe('Phase 4 Automation & Self-Service UI Workflows', () => {
  test('unified student-parent registration -> activation -> parent login & mobile self-service', async ({ page }) => {
    const seed = loadSeedState();
    const mon = attachBrowserMonitor(page, [seed.admin.password]);
    const admNo = `PW4-${seed.run_id}`;
    const parentName = `Parent ${admNo}`;
    const parentMobile = `+9188${String(Math.floor(10000000 + Math.random() * 89999999))}`;
    const parentPass = 'ActivatedPass!99';

    // 1. Admin registers student + new parent via Unified Registration
    await loginAsRole(page, '/login/admin', seed.admin.email, seed.admin.password);
    await page.getByRole('link', { name: /Students/i }).click();
    await expect(page).toHaveURL(/\/admin\/students/);

    await page.getByRole('button', { name: /Register Student/i }).click();
    const modal = page.locator('form');
    const inputs = modal.locator('input');
    await inputs.nth(0).fill(admNo); // Admission Number
    await inputs.nth(1).fill(`Student ${admNo}`); // Full Name
    await inputs.nth(2).fill('5'); // Class
    await inputs.nth(3).fill('A'); // Division
    await inputs.nth(4).fill('221B Baker Street'); // Residential Address
    await modal.getByPlaceholder('+91 9876543210').fill(parentMobile);
    await inputs.nth(6).fill(parentName); // Parent Full Name
    await page.getByRole('button', { name: /Register Student & Parent/i }).click();

    // 2. Capture one-time activation URL from banner
    const codeEl = page.locator('code').first();
    await expect(codeEl).toBeVisible({ timeout: 10000 });
    const activationUrl = (await codeEl.innerText()).trim();
    expect(activationUrl).toContain('/activate-account?token=');

    // 3. Open activation link and set parent password
    const parsed = new URL(activationUrl);
    await page.goto(`${parsed.pathname}${parsed.search}`);
    await expect(page.getByText(parentName)).toBeVisible();
    await page.getByPlaceholder('Enter a strong password').fill(parentPass);
    await page.getByPlaceholder('Re-enter password').fill(parentPass);
    await page.getByRole('button', { name: /Activate Account & Set Password/i }).click();
    await expect(page.getByText('Account Activated')).toBeVisible();

    // 4. Logout admin cleanly, then activated parent logs in on mobile viewport
    await page.goto('/admin');
    await page.getByRole('button', { name: /Sign Out/i }).click();
    await page.setViewportSize({ width: 390, height: 844 });
    await loginAsRole(page, '/login/parent', parentMobile, parentPass);
    await expect(page).toHaveURL(/\/parent/);
    await expect(page.getByText(`Student ${admNo}`).first()).toBeVisible();

    // Open Attendance tab & select tomorrow's date to avoid same-day cutoff
    await page.getByRole('button', { name: /Attendance/i }).click();
    const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
    await page.locator('input[type="date"]').first().fill(tomorrow);

    // Mark Not Travelling Today
    await page.getByRole('button', { name: 'Not Travelling Today' }).click();
    await expect(page.getByText(/Travel preference updated/i).first()).toBeVisible();

    // Calendar & History section
    await expect(page.getByText('Transport Calendar & History')).toBeVisible();

    // Requests & Pickups section
    await page.getByPlaceholder('Short subject...').fill('Temporary stop change');
    await page.getByPlaceholder('Details for school transport admin...').fill('Please drop at main gate tomorrow.');
    await page.getByRole('button', { name: /Submit Request/i }).click();
    await expect(page.getByText('Temporary stop change')).toBeVisible();

    await page.getByPlaceholder('Full name of authorized person').fill('Uncle Test');
    await page.getByPlaceholder('Relationship (e.g. Uncle)').fill('Uncle');
    await page.getByPlaceholder('Mobile (+91...)').fill('+919888777666');
    await page.getByRole('button', { name: /Save Pick-up/i }).click();
    await expect(page.getByText('Uncle Test (Uncle)')).toBeVisible();

    expect(mon.consoleErrors).toEqual([]);
    expect(mon.pageErrors).toEqual([]);
    expect(mon.failedApiRequests).toEqual([]);
  });

  test('admin compliance docs & recurring trip schedules UI', async ({ page }) => {
    const seed = loadSeedState();
    const mon = attachBrowserMonitor(page, [seed.admin.password]);
    const docNum = `PW4-${seed.run_id}-DOC`;

    await loginAsRole(page, '/login/admin', seed.admin.email, seed.admin.password);

    // 1. Compliance & Docs page
    await page.getByRole('link', { name: /Compliance & Docs/i }).click();
    await expect(page).toHaveURL(/\/admin\/maintenance/);
    await expect(page.getByRole('heading', { name: /Vehicle Compliance/i })).toBeVisible();
    await expect(page.getByText('No vehicle documents recorded').or(page.locator('table'))).toBeVisible();
    await page.getByRole('button', { name: /Add Vehicle Document/i }).click();
    await page.locator('form select').first().selectOption({ index: 0 });
    await page.locator('input[type="date"]').fill('2027-06-30');
    await page.locator('form input').nth(1).fill(docNum);
    await page.getByRole('button', { name: /Save Document/i }).click();
    await expect(page.getByText(docNum)).toBeVisible();

    // 2. Trip Planning -> Recurring Schedules modal
    await page.getByRole('link', { name: /Trip Planning/i }).click();
    await expect(page).toHaveURL(/\/admin\/trip-planning/);
    await page.getByRole('button', { name: /Schedules/i }).click();
    await expect(page.getByText('Recurring Trip Schedules & Auto-Generation')).toBeVisible();
    await page.keyboard.press('Escape').catch(() => {});

    // 3. Auto-Generate Preview, School Calendar & Vehicle Substitutions at Tablet viewport
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto('/admin/trip-planning');
    await page.getByRole('button', { name: /Auto-Generate Preview/i }).click();
    await expect(page.getByText('Assignment-Driven Trip Generation Preview')).toBeVisible();
    await page.getByRole('button', { name: /Generate Trips for Date/i }).click();

    await page.goto('/admin/trip-planning');
    await page.getByRole('button', { name: /School Calendar/i }).click();
    await expect(page.getByText('School Academic Calendar')).toBeVisible();

    await page.goto('/admin/trip-planning');
    await page.getByRole('button', { name: /Vehicle Substitutions/i }).click();
    await expect(page.getByText('Temporary Vehicle Substitutions')).toBeVisible();

    expect(mon.consoleErrors).toEqual([]);
    expect(mon.pageErrors).toEqual([]);
    expect(mon.failedApiRequests).toEqual([]);
  });
});

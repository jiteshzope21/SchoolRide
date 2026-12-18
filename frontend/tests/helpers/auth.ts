import fs from 'fs';
import { Page } from '@playwright/test';
import { PW_STATE_FILE } from './global-setup';

export interface SeedState {
  run_id: string;
  admin: { email: string; password: string };
  parent: { mobile: string; password: string; child1_name: string; child2_name: string; unrelated_student_id: string };
  driver: { mobile: string; password: string; name: string };
  vehicle_reg: string;
  route_name: string;
  trip_id: string;
}

export function loadSeedState(): SeedState {
  return JSON.parse(fs.readFileSync(PW_STATE_FILE, 'utf-8')) as SeedState;
}

export async function loginAsRole(
  page: Page,
  rolePath: '/login/admin' | '/login/parent' | '/login/driver',
  identifier: string,
  password: string
) {
  await page.goto(rolePath);
  await page.locator('input[name="identifier"]').fill(identifier);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole('button', { name: /Sign In/i }).click();
}

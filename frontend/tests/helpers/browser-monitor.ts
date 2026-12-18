import { Page } from '@playwright/test';

export interface PageMonitorResult {
  consoleErrors: string[];
  pageErrors: string[];
  failedApiRequests: string[];
  externalTileFailures: string[];
}

export function attachBrowserMonitor(page: Page, sensitiveValues: string[] = []): PageMonitorResult {
  const result: PageMonitorResult = {
    consoleErrors: [],
    pageErrors: [],
    failedApiRequests: [],
    externalTileFailures: [],
  };

  page.on('console', (msg) => {
    const text = msg.text();
    for (const secret of sensitiveValues) {
      if (secret && text.includes(secret)) {
        result.consoleErrors.push(`SECURITY_LEAK: Sensitive value found in console`);
      }
    }
    if (msg.type() === 'error') {
      // Ignore external OSM tile network errors
      if (text.includes('tile.openstreetmap.org')) {
        result.externalTileFailures.push(text);
        return;
      }
      result.consoleErrors.push(text);
    }
  });

  page.on('pageerror', (err) => {
    result.pageErrors.push(err.message);
  });

  page.on('response', (resp) => {
    const url = resp.url();
    if (url.includes('tile.openstreetmap.org')) {
      if (resp.status() >= 400) result.externalTileFailures.push(`${resp.status()} ${url}`);
      return;
    }
    if (url.includes('/api/v1/') && resp.status() >= 400) {
      if (resp.status() >= 500 || url.includes('/auth/refresh')) {
        result.failedApiRequests.push(`${resp.status()} ${url}`);
      }
    }
  });

  return result;
}

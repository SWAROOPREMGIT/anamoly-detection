import { mkdir } from 'node:fs/promises';
import { expect, test } from '@playwright/test';
import { generatedVideo } from './mock-api';

const routes = [
  ['overview', '/', 'Overview'], ['analysis', '/detection', 'Video Analysis'], ['monitoring', '/monitoring', 'Monitoring'],
  ['events', '/alerts', 'Event Log'], ['analytics', '/analytics', 'Analytics'], ['models', '/models', 'Model Laboratory'],
  ['settings', '/settings', 'Settings'], ['sources', '/cameras', 'Monitoring sources'],
] as const;

for (const [mode, width, height] of [['desktop', 1440, 900], ['mobile', 390, 844]] as const) {
  for (const theme of ['obsidian', 'porcelain'] as const) {
    test('capture ' + mode + ' · ' + theme + ' @visual', async ({ page }) => {
      test.setTimeout(75_000);
      await mkdir('.artifacts/screenshots', { recursive: true });
      await page.setViewportSize({ width, height });
      await page.addInitScript(value => localStorage.setItem('anomalyguard.theme', value), theme);
      for (const [name, path, title] of routes) {
        await page.goto(path + '?demo=1');
        await expect(page.getByRole('heading', { level: 1, name: title, exact: true })).toBeVisible();
        await expect(page.getByText(/^Backend (online|offline|unavailable)$/)).toBeVisible();
        if (name === 'overview' || name === 'analytics')
          await expect(page.getByRole('img', { name: 'Completed and flagged analyses by day' })).toBeVisible();
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: '.artifacts/screenshots/' + mode + '-' + theme + '-' + name + '.png',
          fullPage: true, animations: 'disabled' });
        if (name === 'analysis' && mode === 'desktop') {
          await page.getByLabel('Video file', { exact: true }).setInputFiles(await generatedVideo(page));
          await page.getByRole('button', { name: 'Analyze video', exact: true }).click();
          await expect(page.getByRole('heading', { name: 'Normal Activity', level: 3 })).toBeVisible();
          await page.screenshot({ path: '.artifacts/screenshots/' + mode + '-' + theme + '-analysis-result.png',
            fullPage: true, animations: 'disabled' });
        }
      }
    });
  }
}

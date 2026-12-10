import { expect, test } from '@playwright/test';
import { generatedVideo, mockApi } from './mock-api';

const paths = [
  ['/', 'Overview'], ['/detection', 'Video Analysis'], ['/monitoring', 'Monitoring'], ['/alerts', 'Event Log'],
  ['/analytics', 'Analytics'], ['/models', 'Model Laboratory'], ['/settings', 'Settings'], ['/cameras', 'Monitoring sources'],
] as const;

test('each original and new route loads without a page error', async ({ page }) => {
  await mockApi(page);
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  for (const [path, heading] of paths) {
    await page.goto(path);
    await expect(page.getByRole('heading', { name: heading, level: 1, exact: true })).toBeVisible();
  }
  expect(errors).toEqual([]);
});

test('theme and motion preferences survive reload', async ({ page }) => {
  await mockApi(page);
  await page.goto('/settings');
  await page.getByRole('button', { name: 'Switch to Porcelain' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'porcelain');
  await expect(page.locator('body')).toHaveCSS('background-color', 'rgb(255, 255, 255)');
  await page.getByRole('checkbox', { name: 'Reduce motion' }).check();
  await page.reload();
  await expect(page.getByRole('radio', { name: 'Porcelain' })).toBeChecked();
  await expect(page.locator('html')).toHaveAttribute('data-motion', 'reduce');
  await page.getByRole('radio', { name: 'Obsidian' }).check();
  await expect(page.locator('body')).toHaveCSS('background-color', 'rgb(0, 0, 0)');
});

test('mobile drawer closes on Escape and supports route navigation', async ({ page }) => {
  await mockApi(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  const trigger = page.getByRole('button', { name: 'Open navigation' });
  await trigger.focus();
  await page.keyboard.press('Enter');
  const drawer = page.getByRole('dialog', { name: 'Navigation' });
  await expect(drawer).toBeVisible();
  await expect(drawer.getByRole('button', { name: 'Close navigation' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(drawer).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await trigger.click();
  await drawer.getByRole('link', { name: 'Model Laboratory' }).click();
  await expect(page.getByRole('heading', { name: 'Model Laboratory', level: 1 })).toBeVisible();
  await page.getByRole('tab', { name: 'R3D-18' }).focus();
  await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('tab', { name: 'ConvLSTM' })).toBeFocused();
  await expect(page.getByRole('tab', { name: 'ConvLSTM' })).toHaveAttribute('aria-selected', 'true');
});

test('an authorized generated clip stays local until a single valid multipart upload', async ({ page }) => {
  const calls = await mockApi(page, { empty: true });
  await page.goto('/detection');
  const input = page.getByLabel('Video file', { exact: true });
  await input.setInputFiles({ name: 'not-video.txt', mimeType: 'text/plain', buffer: Buffer.from('example') });
  await expect(page.getByRole('alert')).toContainText('Choose an MP4');
  await input.setInputFiles(await generatedVideo(page));
  const preview = page.getByLabel('Local clip preview');
  await expect(preview).toHaveAttribute('src', /^blob:/);
  await expect.poll(() => preview.evaluate((video: HTMLVideoElement) => video.videoWidth)).toBe(128);
  expect(calls.filter(call => call.method === 'POST').length).toBe(0);
  await page.getByRole('button', { name: 'Analyze video', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Normal Activity', level: 3 })).toBeVisible();
  await expect(page.getByText('430 ms', { exact: true })).toBeVisible();
  const uploads = calls.filter(call => call.path === '/api/detection/upload');
  expect(uploads).toHaveLength(1);
  expect(uploads[0].contentType).toMatch(/multipart\/form-data; boundary=/);
  expect(uploads[0].body).toContain('name="video"; filename="generated-study.webm"');
  await page.getByRole('button', { name: 'Remove selected video' }).click();
  await expect(preview).toHaveCount(0);
});

test('a failed upload shows a useful error and is not retried', async ({ page }) => {
  const calls = await mockApi(page, { empty: true, failUpload: true });
  await page.goto('/detection');
  await page.getByLabel('Video file', { exact: true }).setInputFiles(await generatedVideo(page));
  await page.getByRole('button', { name: 'Analyze video', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('backend could not complete');
  expect(calls.filter(call => call.path === '/api/detection/upload')).toHaveLength(1);
});

test('canceling an upload discards the late response', async ({ page }) => {
  const calls = await mockApi(page, { empty: true, uploadDelay: 1700 });
  await page.goto('/detection');
  await page.getByLabel('Video file', { exact: true }).setInputFiles(await generatedVideo(page));
  await page.getByRole('button', { name: 'Analyze video', exact: true }).click();
  await expect.poll(() => calls.filter(call => call.path === '/api/detection/upload').length).toBe(1);
  await page.getByRole('button', { name: 'Cancel request' }).click();
  await expect(page.getByText(/Request canceled/)).toBeVisible();
  await expect.poll(() => calls.find(call => call.path === '/api/detection/upload')?.responded).toBe(true);
  await expect(page.getByRole('heading', { name: 'Waiting for a clip' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Analyze video', exact: true })).toBeEnabled();
});

test('loaded-model check blocks upload and suppresses historical fallback scores', async ({ page }) => {
  const calls = await mockApi(page, { loaded: false });
  await page.goto('/detection');
  await expect(page.getByText('Heuristic fallback', { exact: true })).toBeVisible();
  await expect(page.getByText('91.0%', { exact: true })).toHaveCount(0);
  await page.getByLabel('Video file', { exact: true }).setInputFiles(await generatedVideo(page));
  await expect(page.getByRole('button', { name: 'Analyze video', exact: true })).toBeDisabled();
  expect(calls.filter(call => call.path === '/api/detection/upload')).toHaveLength(0);
});

test('offline mode never substitutes fixtures, and demo is explicit', async ({ page }) => {
  await page.route(url => url.pathname.startsWith('/api/'), route => route.abort('connectionrefused'));
  await page.goto('/');
  await expect(page.getByText('Backend offline', { exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Activity unavailable' })).toBeVisible();
  await expect(page.getByText('Synthetic examples', { exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'Explore demo' }).click();
  await expect(page.getByText('Synthetic examples', { exact: true })).toBeVisible();
  await expect(page.getByText('Backend offline', { exact: true })).toBeVisible();
  await expect(page.getByRole('img', { name: 'Completed and flagged analyses by day' })).toBeVisible();
  await page.getByRole('button', { name: 'Exit demo' }).click();
  await expect(page.getByText('Synthetic examples', { exact: true })).toHaveCount(0);
});

test('event filtering, pagination, drawer, and acknowledgement use the existing API', async ({ page }) => {
  const calls = await mockApi(page);
  await page.goto('/alerts');
  await expect(page.getByText('1–8 of 12')).toBeVisible();
  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(page.getByText('9–12 of 12')).toBeVisible();
  await page.getByRole('combobox', { name: 'Severity', exact: true }).selectOption('high');
  await page.getByRole('searchbox', { name: 'Search' }).fill('generated-event-0');
  await page.getByRole('button', { name: 'Review generated-event-0.webm' }).click();
  const drawer = page.getByRole('dialog', { name: 'Review event' });
  await expect(drawer).toBeVisible();
  await drawer.getByRole('button', { name: 'Acknowledge', exact: true }).click();
  await expect(drawer.getByText('Acknowledged', { exact: true })).toBeVisible();
  expect(calls.filter(call => call.method === 'PUT').map(call => call.path)).toEqual(['/api/alerts/event-0/acknowledge']);
});

test('local evaluation import renders validation and only comparable model rows', async ({ page }) => {
  await mockApi(page);
  await page.goto('/models');
  const input = page.getByLabel('Evaluation JSON file');
  const report = { version: 1, model: 'r3d-18', kind: 'validation', dataset: 'Browser test dataset', split: 'validation',
    protocol: 'Fixture threshold', splitFingerprint: 'f'.repeat(64), samples: 14, metrics: { accuracy: 0.66, f1: 0.55 } };
  const load = (value: object) => input.setInputFiles({ name: 'test-report.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(value)) });
  await load({ malformed: true });
  await expect(page.getByRole('alert')).toContainText('v1 evaluation schema');
  await load(report);
  await expect(page.getByText('55.0%', { exact: true })).toBeVisible();
  await load({ ...report, model: 'two-stream', metrics: { f1: 0.58 } });
  await expect(page.getByRole('region', { name: 'Comparable model results' })).toBeVisible();
  await page.getByRole('link', { name: 'Analytics', exact: true }).click();
  await page.getByRole('tab', { name: 'Validation evidence' }).click();
  await expect(page.getByText('58.0%', { exact: true })).toBeVisible();
});

test('monitoring controls require a selected approved source and preserve start/stop paths', async ({ page }) => {
  const calls = await mockApi(page);
  await page.goto('/monitoring');
  const start = page.getByRole('button', { name: 'Start demo session' });
  await expect(start).toBeDisabled();
  await page.getByLabel('Approved demo source').selectOption('local-0');
  await expect(start).toBeDisabled();
  await page.getByRole('checkbox', { name: 'This source is approved for the demo.' }).check();
  await start.click();
  await expect(page.getByRole('button', { name: 'Stop session' })).toBeVisible();
  await expect(page.getByText('82.0%', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Stop session' }).click();
  await expect(start).toBeVisible();
  expect(calls.filter(call => call.method === 'POST').map(call => call.path)).toEqual(['/api/live/start', '/api/live/stop']);
  expect(calls.find(call => call.path === '/api/live/start')?.body).toBe('{"source":"0"}');
});

test('saved sources can be added and removed without showing addresses', async ({ page }) => {
  const calls = await mockApi(page);
  await page.goto('/cameras');
  await expect(page.getByText('Approved fixture source')).toBeVisible();
  await expect(page.getByText(/fixture\.invalid/)).toHaveCount(0);
  await page.getByRole('button', { name: 'Add source' }).click();
  const dialog = page.getByRole('dialog', { name: 'Add monitoring source' });
  await dialog.getByLabel('Source name').fill('Generated source');
  await dialog.getByLabel('Backend camera index').fill('1');
  await dialog.getByRole('button', { name: 'Save source' }).click();
  await expect(page.getByText('Generated source', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Delete Generated source' }).click();
  await page.getByRole('dialog', { name: 'Delete source' }).getByRole('button', { name: 'Delete source', exact: true }).click();
  await expect(page.getByText('Generated source', { exact: true })).toHaveCount(0);
  expect(calls.filter(call => call.method === 'DELETE').map(call => call.path)).toEqual(['/api/cameras/new-source']);
});

test('actual Flask compatibility is read-only', async ({ page }) => {
  test.skip(process.env.ANOMALYGUARD_FLASK_CHECK !== '1', 'Requires the scratch Flask server and Vite proxy');
  const methods: string[] = [];
  page.on('request', request => { if (new URL(request.url()).pathname.startsWith('/api/')) methods.push(request.method()); });
  await page.goto('/');
  await expect(page.getByText('Backend online', { exact: true })).toBeVisible();
  await expect(page.getByText('Unloaded', { exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'No completed analyses' })).toBeVisible();
  await page.getByRole('link', { name: 'Analytics', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'No completed analyses in this range' })).toBeVisible();
  await page.getByRole('link', { name: 'Video Analysis', exact: true }).click();
  await expect(page.getByText('The backend is online. Load a checkpoint to analyze clips.')).toBeVisible();
  expect(methods.every(method => method === 'GET')).toBe(true);
});

test('all routes fit reference desktop, laptop, tablet, and mobile viewports', async ({ page }) => {
  test.setTimeout(120_000);
  await mockApi(page);
  for (const [width, height] of [[1440, 900], [1280, 800], [1024, 768], [768, 1024], [390, 844]]) {
    await page.setViewportSize({ width, height });
    for (const [path, heading] of paths) {
      await page.goto(path + '?demo=1');
      await expect(page.getByRole('heading', { name: heading, level: 1, exact: true })).toBeVisible();
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    }
  }
});

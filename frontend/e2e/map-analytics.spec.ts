import { expect, test, type Locator, type Page } from '@playwright/test';

import { signIn } from './helpers';

const analyticsUser = {
  username: 'e2e_analytics_observer',
  email: 'e2e.analytics@example.test',
  password: 'E2e-observer-password-2026!',
};
const mapPath = '/api/v1/map/observations/';
const statisticsPath = '/api/v1/statistics/';
const personalStatisticsPath = '/api/v1/me/statistics/';
const tilePattern = 'https://*.tile.openstreetmap.org/**';
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScL5QAAAAABJRU5ErkJggg==', 'base64');

async function serveTiles(page: Page, status = 200): Promise<void> {
  await page.route(tilePattern, (route) => route.fulfill({ status, contentType: 'image/png', body: png }));
}

function metric(page: Page | Locator, name: string) {
  return page.locator('article.analytics__metric', { hasText: name }).locator('.analytics__metric-value');
}

test('public map renders a verified marker with a safe real detail link', async ({ page }) => {
  await serveTiles(page);
  const mapResponsePromise = page.waitForResponse((response) => response.url().includes(mapPath));
  await page.goto('/map/');
  const mapData = await (await mapResponsePromise).json();
  const feature = mapData.features.find((item: { properties: { title: string } }) => item.properties.title === 'E2E mappable verified observation');

  expect(feature).toBeDefined();
  await expect(page.getByRole('heading', { name: 'Explore the map' })).toBeVisible();
  await expect(page.locator('.leaflet-marker-icon')).toHaveCount(1);
  await page.locator('.leaflet-marker-icon').click();
  const detailLink = page.getByRole('link', { name: 'View observation' });
  await expect(detailLink).toHaveAttribute('href', feature.properties.detail_url);
  await expect(page.getByText('E2E mappable verified observation', { exact: true })).toBeVisible();
});

test('sensitive observations stay out of map markers while remaining in public statistics', async ({ page }) => {
  await serveTiles(page);
  const mapResponsePromise = page.waitForResponse((response) => response.url().includes(mapPath));
  await page.goto('/map/');
  const mapData = await (await mapResponsePromise).json();
  expect(mapData.features.map((item: { properties: { title: string } }) => item.properties.title)).not.toContain('E2E sensitive verified observation');

  const statisticsResponsePromise = page.waitForResponse((response) => response.url().includes(statisticsPath));
  await page.goto('/statistics/');
  const statistics = await (await statisticsResponsePromise).json();
  expect(statistics.total_observations).toBe(2);
  expect(statistics.by_category).toContainEqual({ category: 'Wildlife Observation', count: 1 });
});

test('map API failure presents retry and restores the real marker', async ({ page }) => {
  await serveTiles(page);
  let requests = 0;
  await page.route(`**${mapPath}`, async (route) => {
    requests += 1;
    if (requests === 1) {
      await route.fulfill({ status: 503, contentType: 'application/json', body: '{}' });
      return;
    }
    await route.continue();
  });

  await page.goto('/map/');
  await expect(page.getByText('The map could not load.')).toBeVisible();
  await page.getByRole('button', { name: 'Try again' }).click();

  await expect(page.locator('.leaflet-marker-icon')).toHaveCount(1);
  expect(requests).toBe(2);
});

test('tile failure preserves markers and retries tiles without refetching map data', async ({ page }) => {
  let mapRequests = 0;
  let tileRequests = 0;
  await page.route(`**${mapPath}`, async (route) => {
    mapRequests += 1;
    await route.continue();
  });
  await page.route(tilePattern, async (route) => {
    tileRequests += 1;
    await route.abort('failed');
  });

  await page.goto('/map/');
  await expect(page.locator('.leaflet-marker-icon')).toHaveCount(1);
  await expect(page.getByText('Map background tiles are unavailable. Observation markers and links remain available.')).toBeVisible();
  const initialTileRequests = tileRequests;
  await page.getByRole('button', { name: 'Retry map background' }).click();

  await expect.poll(() => tileRequests).toBeGreaterThan(initialTileRequests);
  expect(mapRequests).toBe(1);
  await page.locator('.leaflet-marker-icon').click();
  await expect(page.getByRole('link', { name: 'View observation' })).toBeVisible();
});

test('public statistics renders real totals, category data, monthly data, and charts', async ({ page }) => {
  const statisticsResponsePromise = page.waitForResponse((response) => response.url().includes(statisticsPath));
  await page.goto('/statistics/');
  const statistics = await (await statisticsResponsePromise).json();
  const currentMonth = statistics.by_month.find((row: { count: number }) => row.count === 2).month;

  await expect(page.getByRole('heading', { name: 'Public observation statistics' })).toBeVisible();
  await expect(metric(page, 'Total verified observations')).toHaveText('2');
  await expect(page.getByLabel('Observation counts by category')).toContainText('Water Pollution: 1');
  await expect(page.getByLabel('Observation counts by category')).toContainText('Wildlife Observation: 1');
  await expect(page.getByLabel('Monthly observation counts')).toContainText(`${currentMonth}: 2`);
  await expect(page.getByLabel('Bar chart of observations by category')).toBeVisible();
  await expect(page.getByLabel('Line chart of monthly observation activity')).toBeVisible();
});

test('public statistics recovers after an API failure and explicit retry', async ({ page }) => {
  let requests = 0;
  await page.route(`**${statisticsPath}`, async (route) => {
    requests += 1;
    if (requests === 1) {
      await route.fulfill({ status: 503, contentType: 'application/json', body: '{}' });
      return;
    }
    await route.continue();
  });

  await page.goto('/statistics/');
  await expect(page.getByRole('alert')).toContainText('Statistics could not load.');
  await page.getByRole('button', { name: 'Try again' }).click();

  await expect(metric(page, 'Total verified observations')).toHaveText('2');
  expect(requests).toBe(2);
});

test('personal analytics remains account-scoped while rendering workflow totals', async ({ page }) => {
  await signIn(page, analyticsUser);
  const analytics = page.getByRole('region', { name: 'Your analytics' });

  await expect(metric(analytics, 'My observations')).toHaveText('2');
  await expect(metric(analytics, 'Private collections')).toHaveText('1');
  await expect(metric(analytics, 'Unread notifications')).toHaveText('1');
  await expect(analytics.getByLabel('Observation counts by workflow status')).toContainText('Draft: 1');
  await expect(analytics.getByLabel('Observation counts by workflow status')).toContainText('Submitted: 1');
  await expect(analytics.getByLabel('Doughnut chart of observation workflow status')).toBeVisible();
});

test('personal analytics recovers after an API failure and explicit retry', async ({ page }) => {
  let requests = 0;
  await page.route(`**${personalStatisticsPath}`, async (route) => {
    requests += 1;
    if (requests === 1) {
      await route.fulfill({ status: 503, contentType: 'application/json', body: '{}' });
      return;
    }
    await route.continue();
  });
  await signIn(page, analyticsUser);

  await expect(page.getByRole('alert')).toContainText('Your analytics could not load.');
  await page.getByRole('button', { name: 'Try again' }).click();

  await expect(metric(page, 'My observations')).toHaveText('2');
  expect(requests).toBe(2);
});

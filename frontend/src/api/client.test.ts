import {
  ApiHttpError,
  ApiNetworkError,
  ApiResponseError,
  fetchCurrentUserStatistics,
  fetchPublicObservation,
  fetchPublicObservationMap,
  fetchPublicObservations,
  fetchPublicStatistics,
} from './client';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';

const observation = {
  id: 7,
  title: 'River sample',
  description: 'Clear water.',
  category_name: 'Water',
  tags: ['river'],
  observed_at: '2026-12-12T10:00:00Z',
  region_label: 'Sofia',
  latitude: '42.6977',
  longitude: '23.3219',
  location_protected: false,
};

const feature = {
  type: 'Feature',
  id: 7,
  geometry: { type: 'Point', coordinates: [23.3219, 42.6977] },
  properties: {
    observation_id: 7,
    title: 'River sample',
    category: 'Water',
    observation_date: '2026-12-12',
    detail_url: '/observations/7/',
  },
};

const publicStatistics = {
  total_observations: 1,
  by_category: [{ category: 'Water', count: 1 }],
  by_month: [{ month: '2026-12', count: 1 }],
};

const privateStatistics = {
  total_observations: 1,
  by_status: [{ status: 'verified', count: 1 }],
  private_collections: 0,
  unread_notifications: 0,
};

const fetchMock = vi.fn();

function response(body: unknown, { ok = true, status = 200 } = {}): Response {
  return {
    ok,
    status,
    json: vi.fn().mockResolvedValue(body),
  } as unknown as Response;
}

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('public observations', () => {
  test('fetches valid list and detail contracts using same-origin options', async () => {
    fetchMock.mockResolvedValueOnce(response({
      count: 1,
      next: null,
      previous: null,
      results: [observation],
    })).mockResolvedValueOnce(response(observation));

    await expect(fetchPublicObservations()).resolves.toMatchObject({ results: [observation] });
    await expect(fetchPublicObservation(7)).resolves.toEqual(observation);
    expect(fetchMock).toHaveBeenNthCalledWith(1, '/api/v1/observations/', {
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
      signal: undefined,
      cache: undefined,
    });
    expect(fetchMock).toHaveBeenNthCalledWith(2, '/api/v1/observations/7/', expect.objectContaining({
      credentials: 'same-origin',
    }));
  });

  test('encodes category and page query values', async () => {
    fetchMock.mockResolvedValue(response({ count: 0, next: null, previous: null, results: [] }));

    await fetchPublicObservations({ category: 'water & soil', page: 2 });

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/observations/?category=water+%26+soil&page=2',
      expect.anything(),
    );
  });

  test.each([0, -1, 1.5, Number.MAX_SAFE_INTEGER + 1])('rejects invalid page %s before fetching', async (page) => {
    expect(() => fetchPublicObservations({ page })).toThrow(RangeError);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  test.each([0, -1, 1.5, Number.MAX_SAFE_INTEGER + 1])('rejects invalid observation id %s before fetching', async (id) => {
    expect(() => fetchPublicObservation(id)).toThrow(RangeError);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  test('accepts nullable coordinates but rejects malformed coordinate values', async () => {
    fetchMock.mockResolvedValueOnce(response({ ...observation, latitude: null, longitude: null }));
    await expect(fetchPublicObservation(7)).resolves.toMatchObject({ latitude: null, longitude: null });

    fetchMock.mockResolvedValueOnce(response({ ...observation, latitude: '91' }));
    await expect(fetchPublicObservation(7)).rejects.toBeInstanceOf(ApiResponseError);
  });

  test('does not follow external pagination links returned by the API', async () => {
    fetchMock.mockResolvedValue(response({
      count: 1,
      next: 'https://invalid.example/observations/?page=2',
      previous: null,
      results: [observation],
    }));

    await fetchPublicObservations();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toMatch(/^\/api\/v1\//);
  });
});

describe('public map data', () => {
  test.each([
    [{ features: [], metadata: { limit: 500, returned: 0, truncated: false } }],
    [{ features: [feature], metadata: { limit: 500, returned: 1, truncated: true } }],
  ])('accepts valid GeoJSON map responses', async ({ features, metadata }) => {
    fetchMock.mockResolvedValue(response({ type: 'FeatureCollection', features, metadata }));

    await expect(fetchPublicObservationMap({ category: 'water' })).resolves.toMatchObject({ features, metadata });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/map/observations/?category=water',
      expect.objectContaining({ credentials: 'same-origin' }),
    );
  });

  test.each([
    [Number.NaN, 42.7],
    [181, 42.7],
    [23.3, Number.POSITIVE_INFINITY],
    [23.3, -91],
  ])('rejects invalid map coordinates (%s, %s)', async (longitude, latitude) => {
    fetchMock.mockResolvedValue(response({
      type: 'FeatureCollection',
      features: [{ ...feature, geometry: { type: 'Point', coordinates: [longitude, latitude] } }],
      metadata: { limit: 500, returned: 1, truncated: false },
    }));

    await expect(fetchPublicObservationMap()).rejects.toBeInstanceOf(ApiResponseError);
  });
});

describe('statistics', () => {
  test('accepts public and current-user statistics and preserves private no-store policy', async () => {
    fetchMock.mockResolvedValueOnce(response(publicStatistics)).mockResolvedValueOnce(response(privateStatistics));

    await expect(fetchPublicStatistics()).resolves.toEqual(publicStatistics);
    await expect(fetchCurrentUserStatistics()).resolves.toEqual(privateStatistics);
    expect(fetchMock).toHaveBeenNthCalledWith(2, '/api/v1/me/statistics/', expect.objectContaining({
      cache: 'no-store',
      credentials: 'same-origin',
    }));
  });

  test.each([-1, 1.5, Number.MAX_SAFE_INTEGER + 1, '1'])('rejects invalid public counters: %s', async (count) => {
    fetchMock.mockResolvedValue(response({ ...publicStatistics, total_observations: count }));

    await expect(fetchPublicStatistics()).rejects.toBeInstanceOf(ApiResponseError);
  });

  test.each([-1, 1.5, Number.MAX_SAFE_INTEGER + 1, '1'])('rejects invalid private counters: %s', async (count) => {
    fetchMock.mockResolvedValue(response({ ...privateStatistics, unread_notifications: count }));

    await expect(fetchCurrentUserStatistics()).rejects.toBeInstanceOf(ApiResponseError);
  });
});

describe('request failures and cancellation', () => {
  test('preserves HTTP error status and parsed body', async () => {
    fetchMock.mockResolvedValue(response({ detail: 'Not found' }, { ok: false, status: 404 }));

    const request = expect(fetchPublicObservation(7)).rejects;
    await request.toBeInstanceOf(ApiHttpError);
    await request.toMatchObject({
      name: 'ApiHttpError',
      status: 404,
      url: '/api/v1/observations/7/',
      body: { detail: 'Not found' },
    });
  });

  test('wraps network failures with the request URL', async () => {
    fetchMock.mockRejectedValue(new TypeError('offline'));

    const request = expect(fetchPublicStatistics()).rejects;
    await request.toBeInstanceOf(ApiNetworkError);
    await request.toMatchObject({
      name: 'ApiNetworkError',
      url: '/api/v1/statistics/',
    });
  });

  test('rejects malformed JSON and invalid response structures', async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: vi.fn().mockRejectedValue(new SyntaxError('invalid JSON')),
    } as unknown as Response).mockResolvedValueOnce(response({ total_observations: 1 }));

    await expect(fetchPublicStatistics()).rejects.toBeInstanceOf(ApiResponseError);
    await expect(fetchPublicStatistics()).rejects.toBeInstanceOf(ApiResponseError);
  });

  test('propagates AbortError from fetch and JSON parsing', async () => {
    const fetchAbort = new DOMException('cancelled', 'AbortError');
    const jsonAbort = new DOMException('cancelled', 'AbortError');
    fetchMock.mockRejectedValueOnce(fetchAbort).mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: vi.fn().mockRejectedValue(jsonAbort),
    } as unknown as Response);

    await expect(fetchPublicStatistics()).rejects.toBe(fetchAbort);
    await expect(fetchPublicStatistics()).rejects.toBe(jsonAbort);
  });

  test('forwards AbortSignal to fetch', async () => {
    const controller = new AbortController();
    fetchMock.mockResolvedValue(response(publicStatistics));

    await fetchPublicStatistics({ signal: controller.signal });

    expect(fetchMock).toHaveBeenCalledWith('/api/v1/statistics/', expect.objectContaining({
      signal: controller.signal,
    }));
  });
});

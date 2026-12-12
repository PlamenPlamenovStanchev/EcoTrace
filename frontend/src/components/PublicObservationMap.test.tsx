import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';

const api = vi.hoisted(() => ({ fetchPublicObservationMap: vi.fn() }));
const leaflet = vi.hoisted(() => {
  const maps: Array<{ fitBounds: ReturnType<typeof vi.fn>; remove: ReturnType<typeof vi.fn> }> = [];
  const markers: Array<{ coordinates: [number, number]; popup: HTMLElement }> = [];
  const tiles: Array<{ redraw: ReturnType<typeof vi.fn> }> = [];
  const tileErrorHandlers: Array<() => void> = [];
  return {
    maps,
    markers,
    tiles,
    tileErrorHandlers,
    reset() {
      maps.length = 0;
      markers.length = 0;
      tiles.length = 0;
      tileErrorHandlers.length = 0;
    },
  };
});

vi.mock('../api/client', () => api);
vi.mock('leaflet', () => ({
  default: {
    Icon: { Default: { mergeOptions: vi.fn() } },
    map: vi.fn(() => {
      const map = { setView: vi.fn(), fitBounds: vi.fn(), remove: vi.fn() };
      map.setView.mockReturnValue(map);
      leaflet.maps.push(map);
      return map;
    }),
    tileLayer: vi.fn(() => {
      const tile = {
        on: vi.fn((event: string, handler: () => void) => {
          if (event === 'tileerror') leaflet.tileErrorHandlers.push(handler);
          return tile;
        }),
        addTo: vi.fn(),
        redraw: vi.fn(),
      };
      tile.addTo.mockReturnValue(tile);
      leaflet.tiles.push(tile);
      return tile;
    }),
    latLngBounds: vi.fn(() => {
      const bounds = { extend: vi.fn(), pad: vi.fn() };
      bounds.pad.mockReturnValue(bounds);
      return bounds;
    }),
    marker: vi.fn((coordinates: [number, number]) => {
      const marker = {
        bindPopup: vi.fn((popup: HTMLElement) => {
          leaflet.markers.push({ coordinates, popup });
          return marker;
        }),
        addTo: vi.fn(),
      };
      marker.addTo.mockReturnValue(marker);
      return marker;
    }),
  },
}));

import PublicObservationMap from './PublicObservationMap';

const feature = (detailUrl = '/observations/7/') => ({
  type: 'Feature' as const,
  id: 7,
  geometry: { type: 'Point' as const, coordinates: [23.3219, 42.6977] as [number, number] },
  properties: {
    observation_id: 7,
    title: '<img src=x>',
    category: 'Water',
    observation_date: '2026-12-12',
    detail_url: detailUrl,
  },
});

function mapResponse(features = [feature()], truncated = false) {
  return { type: 'FeatureCollection' as const, features, metadata: { limit: 500, returned: features.length, truncated } };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((next) => { resolve = next; });
  return { promise, resolve };
}

beforeEach(() => {
  api.fetchPublicObservationMap.mockReset();
  leaflet.reset();
});

afterEach(() => {
  vi.clearAllMocks();
});

describe('PublicObservationMap', () => {
  test('renders loading and then the empty state', async () => {
    api.fetchPublicObservationMap.mockResolvedValue(mapResponse([]));

    render(<PublicObservationMap />);

    expect(screen.getByRole('status')).toHaveTextContent('Loading public observations');
    expect(await screen.findByText('No public observations with mappable locations are available yet.')).toBeInTheDocument();
  });

  test('renders markers with latitude/longitude conversion and safe popup content', async () => {
    api.fetchPublicObservationMap.mockResolvedValue(mapResponse());

    render(<PublicObservationMap />);

    await waitFor(() => expect(leaflet.markers).toHaveLength(1));
    const marker = leaflet.markers[0];
    expect(marker.coordinates).toEqual([42.6977, 23.3219]);
    expect(marker.popup.textContent).toContain('<img src=x>');
    expect(marker.popup.querySelector('img')).toBeNull();
    expect(marker.popup.querySelector('a')).toHaveAttribute('href', '/observations/7/');
  });

  test.each(['https://invalid.example/observations/7/', '/observations/not-an-id/'])(
    'does not create popup links for unsafe detail URL %s',
    async (detailUrl) => {
      api.fetchPublicObservationMap.mockResolvedValue(mapResponse([feature(detailUrl)]));

      render(<PublicObservationMap />);

      await waitFor(() => expect(leaflet.markers).toHaveLength(1));
      expect(leaflet.markers[0].popup.querySelector('a')).toBeNull();
    },
  );

  test('strips query data from otherwise valid detail paths', async () => {
    api.fetchPublicObservationMap.mockResolvedValue(mapResponse([feature('/observations/7/?next=/')]));

    render(<PublicObservationMap />);

    await waitFor(() => expect(leaflet.markers).toHaveLength(1));
    expect(leaflet.markers[0].popup.querySelector('a')).toHaveAttribute('href', '/observations/7/');
  });

  test('retries a failed API request and returns to the ready state', async () => {
    api.fetchPublicObservationMap.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(mapResponse());
    const user = userEvent.setup();

    render(<PublicObservationMap />);

    await user.click(await screen.findByRole('button', { name: 'Try again' }));

    await waitFor(() => expect(api.fetchPublicObservationMap).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(leaflet.markers).toHaveLength(1));
    expect(leaflet.maps[0].remove).toHaveBeenCalledTimes(1);
  });

  test('shows truncation and retries tile backgrounds independently of API requests', async () => {
    api.fetchPublicObservationMap.mockResolvedValue(mapResponse([feature()], true));
    const user = userEvent.setup();

    render(<PublicObservationMap />);

    expect(await screen.findByText('Showing the first 500 matching observations.')).toBeInTheDocument();
    act(() => leaflet.tileErrorHandlers[0]());
    await user.click(await screen.findByRole('button', { name: 'Retry map background' }));

    expect(leaflet.tiles[0].redraw).toHaveBeenCalledTimes(1);
    expect(api.fetchPublicObservationMap).toHaveBeenCalledTimes(1);
  });

  test('aborts requests, removes the map, and ignores a stale response after unmount', async () => {
    const request = deferred<ReturnType<typeof mapResponse>>();
    api.fetchPublicObservationMap.mockReturnValue(request.promise);

    const { unmount } = render(<PublicObservationMap />);
    const signal = api.fetchPublicObservationMap.mock.calls[0][0].signal as AbortSignal;
    const map = leaflet.maps[0];
    unmount();
    await act(async () => { request.resolve(mapResponse()); });

    expect(signal.aborted).toBe(true);
    expect(map.remove).toHaveBeenCalledTimes(1);
    expect(leaflet.markers).toHaveLength(0);
  });
});

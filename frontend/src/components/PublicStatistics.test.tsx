import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';

const api = vi.hoisted(() => ({ fetchPublicStatistics: vi.fn() }));

vi.mock('../api/client', () => api);
vi.mock('react-chartjs-2', () => ({ Bar: () => null, Line: () => null }));

import PublicStatistics from './PublicStatistics';

const statistics = {
  total_observations: 3,
  by_category: [{ category: 'Water', count: 2 }, { category: 'Air', count: 1 }],
  by_month: [{ month: '2026-11', count: 1 }, { month: '2026-12', count: 2 }],
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((next) => { resolve = next; });
  return { promise, resolve };
}

beforeEach(() => {
  api.fetchPublicStatistics.mockReset();
});

afterEach(() => {
  vi.clearAllMocks();
});

describe('PublicStatistics', () => {
  test('keeps its H1 visible while loading', () => {
    api.fetchPublicStatistics.mockReturnValue(new Promise(() => undefined));

    render(<PublicStatistics />);

    expect(screen.getByRole('heading', { level: 1, name: 'Public observation statistics' })).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Loading public statistics');
  });

  test('renders verified totals and accessible category/month summaries', async () => {
    api.fetchPublicStatistics.mockResolvedValue(statistics);

    render(<PublicStatistics />);

    expect(await screen.findByText('3')).toBeInTheDocument();
    expect(screen.getByRole('list', { name: 'Observation counts by category' })).toHaveTextContent('Water: 2');
    expect(screen.getByRole('list', { name: 'Monthly observation counts' })).toHaveTextContent('2026-12: 2');
  });

  test('renders the empty public-observation state', async () => {
    api.fetchPublicStatistics.mockResolvedValue({ ...statistics, total_observations: 0 });

    render(<PublicStatistics />);

    expect(await screen.findByText('No verified public observations are available yet.')).toBeInTheDocument();
    expect(screen.getByText('0')).toBeInTheDocument();
  });

  test('retries after an API failure', async () => {
    api.fetchPublicStatistics.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(statistics);
    const user = userEvent.setup();

    render(<PublicStatistics />);

    await user.click(await screen.findByRole('button', { name: 'Try again' }));

    await waitFor(() => expect(api.fetchPublicStatistics).toHaveBeenCalledTimes(2));
    expect(await screen.findByText('3')).toBeInTheDocument();
  });

  test('aborts the request when unmounted', () => {
    const request = deferred<typeof statistics>();
    api.fetchPublicStatistics.mockReturnValue(request.promise);

    const { unmount } = render(<PublicStatistics />);
    const signal = api.fetchPublicStatistics.mock.calls[0][0].signal as AbortSignal;
    unmount();

    expect(signal.aborted).toBe(true);
  });
});

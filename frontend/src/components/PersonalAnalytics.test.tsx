import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';

const api = vi.hoisted(() => ({ fetchCurrentUserStatistics: vi.fn() }));

vi.mock('../api/client', () => api);
vi.mock('react-chartjs-2', () => ({ Doughnut: () => null }));

import PersonalAnalytics from './PersonalAnalytics';

const statistics = {
  total_observations: 4,
  by_status: [{ status: 'verified' as const, count: 3 }, { status: 'draft' as const, count: 1 }],
  private_collections: 2,
  unread_notifications: 1,
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((next) => { resolve = next; });
  return { promise, resolve };
}

beforeEach(() => {
  api.fetchCurrentUserStatistics.mockReset();
});

afterEach(() => {
  vi.clearAllMocks();
});

describe('PersonalAnalytics', () => {
  test('renders its loading state', () => {
    api.fetchCurrentUserStatistics.mockReturnValue(new Promise(() => undefined));

    render(<PersonalAnalytics />);

    expect(screen.getByRole('status')).toHaveTextContent('Loading your analytics');
  });

  test('renders personal counters and workflow summary', async () => {
    api.fetchCurrentUserStatistics.mockResolvedValue(statistics);

    render(<PersonalAnalytics />);

    expect(await screen.findByText('4')).toBeInTheDocument();
    expect(screen.getByText('Private collections').parentElement).toHaveTextContent('2');
    expect(screen.getByRole('list', { name: 'Observation counts by workflow status' })).toHaveTextContent('Verified: 3');
  });

  test('renders the empty-observation state', async () => {
    api.fetchCurrentUserStatistics.mockResolvedValue({ ...statistics, total_observations: 0 });

    render(<PersonalAnalytics />);

    expect(await screen.findByText('You have not created any observations yet.')).toBeInTheDocument();
  });

  test('retries after an API failure', async () => {
    api.fetchCurrentUserStatistics.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(statistics);
    const user = userEvent.setup();

    render(<PersonalAnalytics />);

    await user.click(await screen.findByRole('button', { name: 'Try again' }));

    await waitFor(() => expect(api.fetchCurrentUserStatistics).toHaveBeenCalledTimes(2));
    expect(await screen.findByText('4')).toBeInTheDocument();
  });

  test('aborts the request when unmounted', () => {
    const request = deferred<typeof statistics>();
    api.fetchCurrentUserStatistics.mockReturnValue(request.promise);

    const { unmount } = render(<PersonalAnalytics />);
    const signal = api.fetchCurrentUserStatistics.mock.calls[0][0].signal as AbortSignal;
    unmount();

    expect(signal.aborted).toBe(true);
  });
});

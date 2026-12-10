import { useEffect, useState } from 'react';
import { Doughnut } from 'react-chartjs-2';
import type { ChartOptions } from 'chart.js';
import { fetchCurrentUserStatistics, type CurrentUserStatistics } from '../api/client';
import './chartSetup';
import './Analytics.css';

type State = { kind: 'loading' } | { kind: 'error' } | { kind: 'ready'; data: CurrentUserStatistics };
const statusLabels: Record<string, string> = { draft: 'Draft', submitted: 'Submitted', under_review: 'Under review', needs_info: 'Needs information', verified: 'Verified', rejected: 'Rejected', archived: 'Archived' };
const colors = ['#164a41', '#438568', '#76a68d', '#b7d6c2', '#d6a95b', '#9f1d2b', '#72827c'];
const chartOptions: ChartOptions<'doughnut'> = { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'bottom' } } };

export default function PersonalAnalytics() {
  const [state, setState] = useState<State>({ kind: 'loading' });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setState({ kind: 'loading' });
    fetchCurrentUserStatistics({ signal: controller.signal })
      .then((data) => { if (active) setState({ kind: 'ready', data }); })
      .catch((error: unknown) => { if (active && !(error instanceof DOMException && error.name === 'AbortError')) setState({ kind: 'error' }); });
    return () => { active = false; controller.abort(); };
  }, [attempt]);

  if (state.kind === 'loading') return <p className="analytics__state" role="status">Loading your analytics…</p>;
  if (state.kind === 'error') return <div className="analytics__state analytics__state--error" role="alert">Your analytics could not load.<br /><button className="analytics__retry" type="button" onClick={() => setAttempt((value) => value + 1)}>Try again</button></div>;

  const { data } = state;
  return (
    <div className="analytics">
      <div className="analytics__summary">
        <article className="analytics__metric"><h2>My observations</h2><p className="analytics__metric-value">{data.total_observations}</p></article>
        <article className="analytics__metric"><h2>Private collections</h2><p className="analytics__metric-value">{data.private_collections}</p></article>
        <article className="analytics__metric"><h2>Unread notifications</h2><p className="analytics__metric-value">{data.unread_notifications}</p></article>
      </div>
      {data.total_observations === 0 ? <p className="analytics__state" role="status">You have not created any observations yet.</p> : <section className="analytics__chart" aria-labelledby="status-chart-title">
        <h2 id="status-chart-title">Observation workflow status</h2>
        <div className="analytics__canvas"><Doughnut aria-label="Doughnut chart of observation workflow status" data={{ labels: data.by_status.map((row) => statusLabels[row.status]), datasets: [{ label: 'Observations', data: data.by_status.map((row) => row.count), backgroundColor: colors }] }} options={chartOptions} /></div>
        <ul className="analytics__list" aria-label="Observation counts by workflow status">{data.by_status.map((row) => <li key={row.status}>{statusLabels[row.status]}: {row.count}</li>)}</ul>
      </section>}
    </div>
  );
}

import { useEffect, useState } from 'react';
import { Bar, Line } from 'react-chartjs-2';
import type { ChartOptions } from 'chart.js';
import { fetchPublicStatistics, type PublicStatistics as Statistics } from '../api/client';
import './chartSetup';
import './Analytics.css';

type State = { kind: 'loading' } | { kind: 'error' } | { kind: 'ready'; data: Statistics };

const barChartOptions: ChartOptions<'bar'> = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: { legend: { display: false } },
  scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
};

const lineChartOptions: ChartOptions<'line'> = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: { legend: { display: false } },
  scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
};

export default function PublicStatistics() {
  const [state, setState] = useState<State>({ kind: 'loading' });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setState({ kind: 'loading' });
    fetchPublicStatistics({ signal: controller.signal })
      .then((data) => { if (active) setState({ kind: 'ready', data }); })
      .catch((error: unknown) => {
        if (active && !(error instanceof DOMException && error.name === 'AbortError')) setState({ kind: 'error' });
      });
    return () => { active = false; controller.abort(); };
  }, [attempt]);

  const heading = <><p className="eyebrow">Verified public observations</p><h1>Public observation statistics</h1></>;

  if (state.kind === 'loading') return <div className="analytics">{heading}<p className="analytics__state" role="status">Loading public statistics…</p></div>;
  if (state.kind === 'error') return <div className="analytics">{heading}<div className="analytics__state analytics__state--error" role="alert">Statistics could not load.<br /><button className="analytics__retry" type="button" onClick={() => setAttempt((value) => value + 1)}>Try again</button></div></div>;

  const { data } = state;
  if (data.total_observations === 0) {
    return <div className="analytics">{heading}<div className="analytics__summary"><article className="analytics__metric"><h2>Total verified observations</h2><p className="analytics__metric-value">0</p></article></div><p className="analytics__state" role="status">No verified public observations are available yet.</p></div>;
  }
  return (
    <div className="analytics">
      {heading}
      <div className="analytics__summary"><article className="analytics__metric"><h2>Total verified observations</h2><p className="analytics__metric-value">{data.total_observations}</p></article></div>
      <section className="analytics__chart" aria-labelledby="category-chart-title">
        <h2 id="category-chart-title">Observations by category</h2>
        <div className="analytics__canvas"><Bar aria-label="Bar chart of observations by category" data={{ labels: data.by_category.map((row) => row.category), datasets: [{ label: 'Observations', data: data.by_category.map((row) => row.count), backgroundColor: '#438568', maxBarThickness: 48 }] }} options={barChartOptions} /></div>
        <ul className="analytics__list" aria-label="Observation counts by category">{data.by_category.map((row) => <li key={row.category}>{row.category}: {row.count}</li>)}</ul>
      </section>
      <section className="analytics__chart" aria-labelledby="monthly-chart-title">
        <h2 id="monthly-chart-title">Monthly observation activity</h2>
        <div className="analytics__canvas"><Line aria-label="Line chart of monthly observation activity" data={{ labels: data.by_month.map((row) => row.month), datasets: [{ label: 'Observations', data: data.by_month.map((row) => row.count), borderColor: '#164a41', backgroundColor: '#438568', tension: 0.2 }] }} options={lineChartOptions} /></div>
        <ul className="analytics__list" aria-label="Monthly observation counts">{data.by_month.map((row) => <li key={row.month}>{row.month}: {row.count}</li>)}</ul>
      </section>
    </div>
  );
}

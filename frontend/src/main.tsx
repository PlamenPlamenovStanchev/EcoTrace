import { createRoot } from 'react-dom/client';
import type { ComponentType } from 'react';

function mountIsland(selector: string, load: () => Promise<{ default: ComponentType }>) {
  document.querySelectorAll<HTMLElement>(selector).forEach((element) => {
    load().then(({ default: Component }) => createRoot(element).render(<Component />)).catch(() => undefined);
  });
}

mountIsland('[data-react-island="public-observation-map"]', () => import('./components/PublicObservationMap'));
mountIsland('[data-react-island="public-statistics"]', () => import('./components/PublicStatistics'));
mountIsland('[data-react-island="personal-analytics"]', () => import('./components/PersonalAnalytics'));

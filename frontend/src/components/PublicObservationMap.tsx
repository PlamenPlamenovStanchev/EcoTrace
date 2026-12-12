import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import markerIcon from 'leaflet/dist/images/marker-icon.png';
import markerIconRetina from 'leaflet/dist/images/marker-icon-2x.png';
import markerShadow from 'leaflet/dist/images/marker-shadow.png';
import { fetchPublicObservationMap } from '../api/client';
import './PublicObservationMap.css';

type MapState = 'loading' | 'ready' | 'empty' | 'error';

L.Icon.Default.mergeOptions({
  iconRetinaUrl: markerIconRetina,
  iconUrl: markerIcon,
  shadowUrl: markerShadow,
});

function publicDetailPath(detailUrl: string): string | null {
  try {
    const url = new URL(detailUrl, window.location.origin);
    if (url.origin !== window.location.origin || !/^\/observations\/\d+\/$/.test(url.pathname)) {
      return null;
    }
    return url.pathname;
  } catch {
    return null;
  }
}

function popupContent(title: string, category: string, observedOn: string, detailUrl: string) {
  const container = document.createElement('div');
  const heading = document.createElement('strong');
  heading.textContent = title;
  const metadata = document.createElement('p');
  metadata.textContent = `${category} — observed ${observedOn}`;
  container.append(heading, metadata);

  const detailPath = publicDetailPath(detailUrl);
  if (detailPath) {
    const link = document.createElement('a');
    link.href = detailPath;
    link.textContent = 'View observation';
    container.append(link);
  }
  return container;
}

export default function PublicObservationMap() {
  const mapElement = useRef<HTMLDivElement>(null);
  const tileLayer = useRef<L.TileLayer | null>(null);
  const [state, setState] = useState<MapState>('loading');
  const [attempt, setAttempt] = useState(0);
  const [isTruncated, setIsTruncated] = useState(false);
  const [tilesUnavailable, setTilesUnavailable] = useState(false);

  useEffect(() => {
    if (!mapElement.current) return undefined;

    setState('loading');
    setIsTruncated(false);
    setTilesUnavailable(false);
    const map = L.map(mapElement.current, { scrollWheelZoom: false }).setView([20, 0], 2);
    const controller = new AbortController();
    let active = true;
    const tiles = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      maxZoom: 19,
    });
    tileLayer.current = tiles;
    tiles.on('tileerror', () => { if (active) setTilesUnavailable(true); });
    tiles.addTo(map);
    fetchPublicObservationMap({ signal: controller.signal })
      .then((data) => {
        if (!active) return;
        setIsTruncated(data.metadata.truncated);
        if (data.features.length === 0) {
          setState('empty');
          return;
        }

        const bounds = L.latLngBounds([]);
        data.features.forEach((feature) => {
          const [longitude, latitude] = feature.geometry.coordinates;
          const marker = L.marker([latitude, longitude]);
          marker.bindPopup(popupContent(
            feature.properties.title,
            feature.properties.category,
            feature.properties.observation_date,
            feature.properties.detail_url,
          ));
          marker.addTo(map);
          bounds.extend([latitude, longitude]);
        });
        map.fitBounds(bounds.pad(0.15), { maxZoom: 13 });
        setState('ready');
      })
      .catch((error: unknown) => {
        if (active && !(error instanceof DOMException && error.name === 'AbortError')) {
          setState('error');
        }
      });

    return () => {
      active = false;
      controller.abort();
      tileLayer.current = null;
      map.remove();
    };
  }, [attempt]);

  return (
    <section className="public-map" aria-labelledby="public-map-heading">
      <div className="public-map__heading">
        <div><p className="eyebrow">Verified public observations</p><h1 id="public-map-heading">Explore the map</h1></div>
        {isTruncated && <p className="public-map__notice" role="status">Showing the first 500 matching observations.</p>}
      </div>
      <p className="public-map__status" role="status">
        {state === 'loading' && 'Loading public observations…'}
        {state === 'empty' && 'No public observations with mappable locations are available yet.'}
        {state === 'error' && <>The map could not load. <button type="button" className="public-map__retry" onClick={() => setAttempt((value) => value + 1)}>Try again</button></>}
      </p>
      {tilesUnavailable && <p className="public-map__notice" role="status">Map background tiles are unavailable. Observation markers and links remain available. <button type="button" className="public-map__retry" onClick={() => { setTilesUnavailable(false); tileLayer.current?.redraw(); }}>Retry map background</button></p>}
      <div ref={mapElement} className="public-map__canvas" aria-label="Map of public environmental observations" />
    </section>
  );
}

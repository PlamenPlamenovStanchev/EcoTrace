const API_ROOT = '/api/v1';

export interface PublicObservation {
  id: number;
  title: string;
  description: string;
  category_name: string;
  tags: string[];
  observed_at: string;
  region_label: string | null;
  latitude: string | null;
  longitude: string | null;
  location_protected: boolean;
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface GeoJsonObservationFeature {
  type: 'Feature';
  id: number;
  geometry: { type: 'Point'; coordinates: [number, number] };
  properties: {
    observation_id: number;
    title: string;
    category: string;
    observation_date: string;
    detail_url: string;
  };
}

export interface PublicObservationMap {
  type: 'FeatureCollection';
  features: GeoJsonObservationFeature[];
  metadata: { limit: number; returned: number; truncated: boolean };
}

export interface CountByCategory {
  category: string;
  count: number;
}

export interface CountByMonth {
  month: string;
  count: number;
}

export interface PublicStatistics {
  total_observations: number;
  by_category: CountByCategory[];
  by_month: CountByMonth[];
}

export type ObservationStatus =
  | 'draft'
  | 'submitted'
  | 'under_review'
  | 'needs_info'
  | 'verified'
  | 'rejected'
  | 'archived';

export interface CurrentUserStatistics {
  total_observations: number;
  by_status: Array<{ status: ObservationStatus; count: number }>;
  private_collections: number;
  unread_notifications: number;
}

export class ApiHttpError extends Error {
  constructor(
    public readonly status: number,
    public readonly url: string,
    public readonly body: unknown,
  ) {
    super(`API request to ${url} failed with HTTP ${status}.`);
    this.name = 'ApiHttpError';
  }
}

export class ApiNetworkError extends Error {
  constructor(public readonly url: string, { cause }: { cause: unknown }) {
    super(`Network request to ${url} failed.`, { cause });
    this.name = 'ApiNetworkError';
  }
}

export class ApiResponseError extends Error {
  constructor(public readonly url: string, message: string) {
    super(`Invalid API response from ${url}: ${message}`);
    this.name = 'ApiResponseError';
  }
}

export interface ApiRequestOptions {
  signal?: AbortSignal;
  cache?: RequestCache;
}

export interface PublicObservationQuery extends ApiRequestOptions {
  category?: string;
  page?: number;
}

export interface PublicObservationMapQuery extends ApiRequestOptions {
  category?: string;
}

type ResponseValidator<T> = (value: unknown) => value is T;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isNullableString(value: unknown): value is string | null {
  return typeof value === 'string' || value === null;
}

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

function isNullableCoordinate(value: unknown, minimum: number, maximum: number): value is string | null {
  if (value === null || typeof value !== 'string' || !value.trim()) return value === null;
  const coordinate = Number(value);
  return Number.isFinite(coordinate) && coordinate >= minimum && coordinate <= maximum;
}

function isCountRow(value: unknown, key: 'category' | 'month'): boolean {
  return isRecord(value) && typeof value[key] === 'string' && isNonNegativeInteger(value.count);
}

function isPublicObservation(value: unknown): value is PublicObservation {
  return isRecord(value)
    && typeof value.id === 'number'
    && typeof value.title === 'string'
    && typeof value.description === 'string'
    && typeof value.category_name === 'string'
    && Array.isArray(value.tags) && value.tags.every((tag) => typeof tag === 'string')
    && typeof value.observed_at === 'string'
    && isNullableString(value.region_label)
    && isNullableCoordinate(value.latitude, -90, 90)
    && isNullableCoordinate(value.longitude, -180, 180)
    && typeof value.location_protected === 'boolean';
}

function isObservationPage(value: unknown): value is PaginatedResponse<PublicObservation> {
  return isRecord(value)
    && isNonNegativeInteger(value.count)
    && isNullableString(value.next)
    && isNullableString(value.previous)
    && Array.isArray(value.results)
    && value.results.every(isPublicObservation);
}

function isPublicObservationMap(value: unknown): value is PublicObservationMap {
  if (!isRecord(value) || value.type !== 'FeatureCollection' || !Array.isArray(value.features)) {
    return false;
  }
  if (!isRecord(value.metadata)
    || !isNonNegativeInteger(value.metadata.limit)
    || !isNonNegativeInteger(value.metadata.returned)
    || typeof value.metadata.truncated !== 'boolean') {
    return false;
  }
  return value.features.every((feature) => isRecord(feature)
    && feature.type === 'Feature'
    && typeof feature.id === 'number'
    && isRecord(feature.geometry)
    && feature.geometry.type === 'Point'
    && Array.isArray(feature.geometry.coordinates)
    && feature.geometry.coordinates.length === 2
    && Number.isFinite(feature.geometry.coordinates[0])
    && Number.isFinite(feature.geometry.coordinates[1])
    && feature.geometry.coordinates[0] >= -180
    && feature.geometry.coordinates[0] <= 180
    && feature.geometry.coordinates[1] >= -90
    && feature.geometry.coordinates[1] <= 90
    && isRecord(feature.properties)
    && typeof feature.properties.observation_id === 'number'
    && typeof feature.properties.title === 'string'
    && typeof feature.properties.category === 'string'
    && typeof feature.properties.observation_date === 'string'
    && typeof feature.properties.detail_url === 'string');
}

function isPublicStatistics(value: unknown): value is PublicStatistics {
  return isRecord(value)
    && isNonNegativeInteger(value.total_observations)
    && Array.isArray(value.by_category)
    && value.by_category.every((row) => isCountRow(row, 'category'))
    && Array.isArray(value.by_month)
    && value.by_month.every((row) => isCountRow(row, 'month'));
}

const observationStatuses = new Set<ObservationStatus>([
  'draft', 'submitted', 'under_review', 'needs_info', 'verified', 'rejected', 'archived',
]);

function isCurrentUserStatistics(value: unknown): value is CurrentUserStatistics {
  return isRecord(value)
    && isNonNegativeInteger(value.total_observations)
    && isNonNegativeInteger(value.private_collections)
    && isNonNegativeInteger(value.unread_notifications)
    && Array.isArray(value.by_status)
    && value.by_status.every((row) => isRecord(row)
      && isNonNegativeInteger(row.count)
      && typeof row.status === 'string'
      && observationStatuses.has(row.status as ObservationStatus));
}

function isAbortError(error: unknown): error is DOMException {
  return error instanceof DOMException && error.name === 'AbortError';
}

async function readJson(response: Response, url: string): Promise<unknown> {
  try {
    return await response.json();
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw new ApiResponseError(url, 'expected a JSON body.');
  }
}

async function getJson<T>(
  path: string,
  validator: ResponseValidator<T>,
  options: ApiRequestOptions = {},
): Promise<T> {
  const url = `${API_ROOT}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
      signal: options.signal,
      cache: options.cache,
    });
  } catch (error) {
    if (isAbortError(error)) {
      throw error;
    }
    throw new ApiNetworkError(url, { cause: error });
  }

  const body = await readJson(response, url);
  if (!response.ok) {
    throw new ApiHttpError(response.status, url, body);
  }
  if (!validator(body)) {
    throw new ApiResponseError(url, 'body does not match the endpoint contract.');
  }
  return body;
}

function queryPath(path: string, query: { category?: string; page?: number }): string {
  const parameters = new URLSearchParams();
  if (query.category) {
    parameters.set('category', query.category);
  }
  if (query.page !== undefined) {
    if (!Number.isSafeInteger(query.page) || query.page < 1) {
      throw new RangeError('page must be a positive integer.');
    }
    parameters.set('page', String(query.page));
  }
  const encoded = parameters.toString();
  return encoded ? `${path}?${encoded}` : path;
}

function observationPath(id: number): string {
  if (!Number.isSafeInteger(id) || id < 1) {
    throw new RangeError('observation id must be a positive integer.');
  }
  return `/observations/${id}/`;
}

export function fetchPublicObservations(options: PublicObservationQuery = {}) {
  return getJson(queryPath('/observations/', options), isObservationPage, options);
}

export function fetchPublicObservation(id: number, options: ApiRequestOptions = {}) {
  return getJson(observationPath(id), isPublicObservation, options);
}

export function fetchPublicObservationMap(options: PublicObservationMapQuery = {}) {
  return getJson(queryPath('/map/observations/', options), isPublicObservationMap, options);
}

export function fetchPublicStatistics(options: ApiRequestOptions = {}) {
  return getJson('/statistics/', isPublicStatistics, options);
}

export function fetchCurrentUserStatistics(options: ApiRequestOptions = {}) {
  return getJson('/me/statistics/', isCurrentUserStatistics, { ...options, cache: 'no-store' });
}

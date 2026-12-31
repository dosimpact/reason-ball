import {
  projectsResponseSchema,
  type TrackerCorrelationPair,
  type TrackerCorrelationsResponse,
  type TrackerModelComparisonResponse,
  type TrackerProjectDetail,
  type TrackerProjectsResponse,
  type TrackerRegressionResponse,
  type TrackerScoreHistoryResponse,
  type TrackerSeriesResponse,
} from "./contracts";

export class TrackerApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const API_BASE = "/api/trackers/v1";

async function fetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { cache: "no-store", signal });
  if (!response.ok) {
    let detail = `요청에 실패했습니다 (HTTP ${response.status}).`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") detail = body.detail;
      else if (typeof body?.error === "string") detail = body.error;
    } catch {
      /* keep fallback message */
    }
    throw new TrackerApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

export async function fetchProjects(signal?: AbortSignal): Promise<TrackerProjectsResponse> {
  const data = await fetchJson<unknown>(`${API_BASE}/projects`, signal);
  return projectsResponseSchema.parse(data);
}

export function fetchProjectDetail(
  projectId: string,
  snapshotId: string,
  signal?: AbortSignal,
): Promise<TrackerProjectDetail> {
  const qs = new URLSearchParams({ snapshotId });
  return fetchJson(`${API_BASE}/projects/${encodeURIComponent(projectId)}?${qs}`, signal);
}

export function fetchProjectSeries(
  projectId: string,
  snapshotId: string,
  signal?: AbortSignal,
): Promise<TrackerSeriesResponse> {
  const qs = new URLSearchParams({ snapshotId });
  return fetchJson(`${API_BASE}/projects/${encodeURIComponent(projectId)}/series?${qs}`, signal);
}

export async function fetchGoldHistoryCsv(
  projectId: string,
  snapshotId: string,
  signal?: AbortSignal,
): Promise<string> {
  const qs = new URLSearchParams({ snapshotId });
  const response = await fetch(
    `${API_BASE}/projects/${encodeURIComponent(projectId)}/history?${qs}`,
    { cache: "no-store", signal },
  );
  if (!response.ok) {
    throw new TrackerApiError(response.status, `일간 CSV 조회 실패 (HTTP ${response.status}).`);
  }
  return response.text();
}

export function fetchScoreHistory(
  projectId: string,
  snapshotId: string,
  signal?: AbortSignal,
): Promise<TrackerScoreHistoryResponse> {
  const qs = new URLSearchParams({ snapshotId });
  return fetchJson(`${API_BASE}/projects/${encodeURIComponent(projectId)}/score-history?${qs}`, signal);
}

export function fetchCorrelations(
  projectId: string,
  snapshotId: string,
  signal?: AbortSignal,
): Promise<TrackerCorrelationsResponse> {
  const qs = new URLSearchParams({ snapshotId });
  return fetchJson(`${API_BASE}/projects/${encodeURIComponent(projectId)}/correlations?${qs}`, signal);
}

export function fetchCorrelationPair(
  projectId: string,
  snapshotId: string,
  pairId: string,
  signal?: AbortSignal,
): Promise<TrackerCorrelationPair & { snapshotId: string; project: string }> {
  const qs = new URLSearchParams({ snapshotId, pair: pairId });
  return fetchJson(`${API_BASE}/projects/${encodeURIComponent(projectId)}/correlations?${qs}`, signal);
}

export function fetchRegression(
  projectId: string,
  snapshotId: string,
  params: { model?: string; years?: number; lag?: number },
  signal?: AbortSignal,
): Promise<TrackerRegressionResponse> {
  const qs = new URLSearchParams({ snapshotId });
  if (params.model) qs.set("model", params.model);
  if (params.years !== undefined) qs.set("years", String(params.years));
  if (params.lag !== undefined) qs.set("lag", String(params.lag));
  return fetchJson(`${API_BASE}/projects/${encodeURIComponent(projectId)}/regression?${qs}`, signal);
}

export function fetchModelComparison(
  projectId: string,
  snapshotId: string,
  signal?: AbortSignal,
): Promise<TrackerModelComparisonResponse> {
  const qs = new URLSearchParams({ snapshotId });
  return fetchJson(`${API_BASE}/projects/${encodeURIComponent(projectId)}/model-comparison?${qs}`, signal);
}

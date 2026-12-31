"use client";

import { useCallback, useEffect, useState } from "react";
import {
  fetchCorrelations,
  fetchGoldHistoryCsv,
  fetchModelComparison,
  fetchProjectDetail,
  fetchProjectSeries,
  fetchProjects,
  fetchScoreHistory,
  TrackerApiError,
} from "../api/client";
import type {
  TrackerCorrelationsResponse,
  TrackerModelComparisonResponse,
  TrackerProjectDetail,
  TrackerProjectsResponse,
  TrackerRow,
  TrackerScoreHistoryResponse,
  TrackerSeriesResponse,
} from "../api/contracts";
import { parseDailyCSV } from "./series";

export interface TrackerBundleState {
  loading: boolean;
  error: string | null;
  errorStatus: number | null;
  registry: TrackerProjectsResponse | null;
  detail: TrackerProjectDetail | null;
  series: TrackerSeriesResponse | null;
  scoreHistory: TrackerScoreHistoryResponse | null;
  correlations: TrackerCorrelationsResponse | null;
  goldRows: TrackerRow[];
  modelComparison: TrackerModelComparisonResponse | null;
  refresh: () => void;
}

export function useTrackerProject(
  projectId: string,
  enabled: boolean,
): TrackerBundleState {
  const [tick, setTick] = useState(0);
  const [state, setState] = useState<Omit<TrackerBundleState, "refresh">>({
    loading: enabled,
    error: null,
    errorStatus: null,
    registry: null,
    detail: null,
    series: null,
    scoreHistory: null,
    correlations: null,
    goldRows: [],
    modelComparison: null,
  });

  const refresh = useCallback(() => {
    setTick(current => current + 1);
  }, []);

  useEffect(() => {
    if (!enabled) {
      setState(prev => ({ ...prev, loading: false }));
      return;
    }
    const controller = new AbortController();
    setState(prev => ({ ...prev, loading: true, error: null, errorStatus: null }));

    const load = async () => {
      try {
        const registry = await fetchProjects(controller.signal);
        const snapshotId = registry.snapshotId;
        const targetSummary = registry.projects.find(item => item.id === projectId);
        if (!targetSummary) {
          throw new TrackerApiError(404, `등록되지 않은 프로젝트입니다: ${projectId}`);
        }
        const isGold = targetSummary.mode === "gold-legacy";
        const isBtc = targetSummary.id === "btc";

        const [detail, series, scoreHistory, correlations, goldCsv, modelComparison] =
          await Promise.all([
            fetchProjectDetail(projectId, snapshotId, controller.signal),
            fetchProjectSeries(projectId, snapshotId, controller.signal),
            fetchScoreHistory(projectId, snapshotId, controller.signal),
            fetchCorrelations(projectId, snapshotId, controller.signal),
            isGold ? fetchGoldHistoryCsv(projectId, snapshotId, controller.signal) : Promise.resolve(null),
            isBtc ? fetchModelComparison(projectId, snapshotId, controller.signal) : Promise.resolve(null),
          ]);

        if (controller.signal.aborted) return;
        setState({
          loading: false,
          error: null,
          errorStatus: null,
          registry,
          detail,
          series,
          scoreHistory,
          correlations,
          goldRows: goldCsv ? parseDailyCSV(goldCsv) : [],
          modelComparison,
        });
      } catch (error) {
        if (controller.signal.aborted) return;
        const status = error instanceof TrackerApiError ? error.status : null;
        const message =
          error instanceof Error ? error.message : "트래커 데이터를 불러오지 못했습니다.";
        setState(prev => ({
          ...prev,
          loading: false,
          error: message,
          errorStatus: status,
        }));
      }
    };

    void load();
    return () => controller.abort();
  }, [projectId, enabled, tick]);

  return { ...state, refresh };
}

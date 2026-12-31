import { z } from "zod/v4";

export const projectSummarySchema = z.object({
  id: z.string(),
  label: z.string(),
  ticker: z.string(),
  underlying: z.string().nullable().optional(),
  mode: z.string(),
  description: z.string().nullable().optional(),
});

export const projectsResponseSchema = z.object({
  snapshotId: z.string(),
  publishedAt: z.string().nullable().optional(),
  defaultProject: z.string(),
  projects: z.array(projectSummarySchema),
});

export type TrackerProjectSummary = z.infer<typeof projectSummarySchema>;
export type TrackerProjectsResponse = z.infer<typeof projectsResponseSchema>;

export interface TrackerRow {
  date: string;
  gold_price: number;
  gold_20d_pct: number;
  real_yield_10y: number;
  real_yield_20d_change_bp: number;
  dollar_index: number;
  dollar_20d_pct: number;
  vix: number;
  vix_20d_pct: number;
  real_yield_z: number;
  dollar_z: number;
  vix_z: number;
  gold_macro_score: number;
}

export interface TrackerSeriesPoint {
  time: string;
  value: number;
}

export interface TrackerSeriesItem {
  unit: string;
  frequency: string;
  source?: string;
  stale?: boolean;
  points: TrackerSeriesPoint[];
}

export interface TrackerSeriesResponse {
  snapshotId: string;
  project: string;
  generated_at?: string | null;
  series: Record<string, TrackerSeriesItem>;
  errors?: Record<string, string>;
}

export interface TrackerTrend {
  cadence: "WoW" | "MoM" | "QoQ" | "YoY";
  change: number;
  unit: string;
  base_date: string;
  current_date: string;
}

export interface TrackerComposite {
  label?: string;
  description?: string;
  score?: number | null;
  signal?: string | null;
  as_of?: string | null;
  axis_contributions?: Record<string, number>;
  axisLabels?: Record<string, string>;
  weights?: Record<string, number>;
  inputs?: Record<string, number>;
  missing?: string[];
  note?: string;
  latest?: {
    score?: number | null;
    signal?: string | null;
    as_of?: string | null;
    axis_contributions?: Record<string, number>;
  } | null;
}

export interface TrackerCausalNode {
  id: string;
  title?: string;
  label?: string;
  kind?: string;
  tone?: string;
  detail?: string;
  group?: string;
  seriesKey?: string;
  role?: string;
}

export interface TrackerCausalEdge {
  id?: string;
  source: string;
  target: string;
  label?: string;
  tone?: string;
  direction?: string;
  description?: string;
  note?: string;
}

export interface TrackerCausalGroup {
  id: string;
  label: string;
  detail?: string;
  edgeIds: string[];
}

export interface TrackerSourceIndicator {
  key: string;
  name: string;
  unit?: string;
  frequency?: string;
  source?: string;
  group?: string;
  timingLabel?: string;
  marketLag?: string;
  releaseLag?: string;
  url?: string;
  note?: string;
  latestObservation?: string | null;
  latestValue?: number | null;
  precision?: string;
  order?: number;
}

export interface TrackerProjectDetail {
  snapshotId: string;
  publishedAt?: string | null;
  id: string;
  mode: "gold-legacy" | "generic" | string;
  meta: {
    id?: string;
    name?: string;
    ticker?: string;
    tickerName?: string;
    underlyingAsset?: string;
    summary?: string;
    asOfDate?: string | null;
    priceAsOf?: string | null;
    scoreNote?: string;
    axes?: Array<{
      name: string;
      weightPct: number;
      coreIndicators?: string[];
      auxiliaryIndicators?: string[];
    }>;
    scoring?: {
      signalLabels?: Record<string, string>;
      thresholds?: Record<string, number>;
      proxy?: { label?: string; description?: string; axisLabels?: Record<string, string> };
      composite?: { label?: string; description?: string; axisLabels?: Record<string, string> };
    };
    productStructure?: {
      description?: string;
      expenseRatioPct?: number | null;
      expenseNote?: string;
      officialUrl?: string;
    };
    runbook?: {
      manualGuide?: string[];
      limits?: string[];
    };
    references?: Array<{ title: string; url: string }>;
  };
  status: {
    generated_at?: string | null;
    as_of?: string | null;
    price_as_of?: string | null;
    errors?: Record<string, string>;
    trends?: Record<string, TrackerTrend>;
    metadata?: {
      generated_at?: string;
      as_of?: string;
      rows?: number;
      source_dates?: Record<string, string>;
      source_names?: Record<string, string>;
    };
    latest?: Record<string, number | string | null>;
    context?: {
      market?: Record<string, { value: number; date?: string; previous?: number | null }>;
      fiscal?: Record<string, { value: number; date?: string; previous?: number | null }>;
      demand?: Record<string, { value: number; month?: string; date?: string; positive_streak?: number }>;
      trends?: Record<string, TrackerTrend>;
      composite?: TrackerComposite;
      errors?: Record<string, string>;
      source_names?: Record<string, string>;
      pressure?: { rising: number; observed: number; label: string } | null;
    };
    spot?: {
      price?: number;
      price_as_of?: string | null;
      fetched_at?: string | null;
      status?: string;
      source?: string;
      error?: string;
    };
    scores?: {
      proxy?: TrackerComposite | null;
      composite?: TrackerComposite | null;
    };
  };
  sources?: {
    indicators?: TrackerSourceIndicator[];
  } | null;
  causal?: {
    seriesKeys?: Record<string, string>;
    nodes?: TrackerCausalNode[];
    edges?: TrackerCausalEdge[];
    groups?: TrackerCausalGroup[];
  } | null;
  decisions?: unknown;
  capabilities?: {
    historyCsv?: boolean;
    scoreHistory?: boolean;
    correlations?: boolean;
    regressionModels?: string[];
    regressionYears?: number[];
    regressionLags?: number[];
    modelComparison?: boolean;
  };
}

export interface TrackerReferencePoint {
  as_of: string;
  recorded_at?: string;
  score: number | null;
  signal?: string | null;
  axis_contributions?: Record<string, number | null | undefined>;
}

export interface TrackerScoreHistoryResponse {
  snapshotId: string;
  project: string;
  snapshots: Array<{
    recorded_at: string;
    as_of?: string | null;
    score: number | null;
    signal?: string | null;
    axis_contributions?: Record<string, number>;
    missing?: string[];
  }>;
  reference?: { points: TrackerReferencePoint[]; method?: string };
  current_reference?: { points: TrackerReferencePoint[]; method?: string };
  proxy_reference?: { points: TrackerReferencePoint[] };
  composite_reference?: { points: TrackerReferencePoint[] };
}

export interface TrackerVariantStats {
  key: string;
  label: string;
  correlation: number | null;
  p_value: number | null;
  n: number;
  start?: string | null;
  end?: string | null;
  source_transform?: string | null;
  target_transform?: string | null;
  error?: string;
  observations?: Array<{ period: string; x: number; y: number }>;
}

export interface TrackerCorrelationPair {
  id: string;
  source: string;
  target: string;
  frequency?: string;
  correlation: number | null;
  p_value: number | null;
  n: number;
  start?: string | null;
  end?: string | null;
  source_transform?: string | null;
  target_transform?: string | null;
  error?: string;
  observations?: Array<{ period: string; x: number; y: number }>;
  gold_variants?: Record<string, TrackerVariantStats>;
  target_variants?: Record<string, TrackerVariantStats>;
}

export interface TrackerCorrelationsResponse {
  snapshotId: string;
  project: string;
  status: string;
  generated_at?: string;
  error?: string;
  pairs: TrackerCorrelationPair[];
}

export interface TrackerRegressionResponse {
  snapshotId: string;
  project: string;
  model: string;
  status: "ready" | "unavailable" | string;
  years?: number;
  lag?: number;
  n?: number;
  requested_start?: string;
  requested_end?: string;
  start?: string;
  end?: string;
  r2?: number;
  adjusted_r2?: number;
  intercept?: number;
  target?: string;
  target_label?: string;
  error?: string;
  excluded_partial_month?: string | null;
  coefficients?: Array<{
    key: string;
    label: string;
    unit?: string;
    coefficient?: number;
    raw?: number;
    standardized?: number;
    p_value?: number;
  }>;
  observations?: Array<{
    month: string;
    actual: number;
    fitted: number;
    residual: number;
  }>;
  method?: {
    target?: string;
    limitations?: string;
  };
}

export interface BtcHorizonStats {
  n: number;
  r: number | null;
  r2: number | null;
  p_naive: number | null;
  p_hac: number | null;
  slope: number | null;
}

export interface TrackerModelComparisonResponse {
  snapshotId: string;
  project: string;
  status?: string;
  generated_at?: string;
  primary_target?: string;
  sample_audit?: {
    common_dates_n?: number;
    common_start?: string | null;
    common_end?: string | null;
    fwd20_valid_n?: number;
    fwd20_missing_tail_n?: number;
    btc_last_date?: string | null;
    note?: string;
  };
  models_common_sample?: Record<string, {
    label: string;
    back_20d?: BtcHorizonStats;
    back_60d?: BtcHorizonStats;
    fwd_20d?: BtcHorizonStats;
    monthly_non_overlapping?: {
      contemporaneous?: BtcHorizonStats;
      next_month?: BtcHorizonStats;
    };
    expanding_oos_fwd20?: {
      n_oos: number;
      start?: string;
      end?: string;
      model?: { rmse: number; mae: number; hit_rate: number | null };
      baseline_zero?: { rmse: number; mae: number; hit_rate: number | null };
      baseline_expanding_mean?: { rmse: number; mae: number; hit_rate: number | null };
      oos_r2_vs_zero?: number | null;
      oos_r2_vs_mean?: number | null;
    };
  }>;
  caveats?: string[];
  error?: string;
}

import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { TrackerWorkspaceView } from "./TrackerWorkspace";
import type { TrackerBundleState } from "../model/use-tracker-project";

const noop = () => {};

const baseRegistry = {
  snapshotId: "snap-story-001",
  publishedAt: "2026-12-31T00:00:00Z",
  defaultProject: "gold",
  projects: [
    { id: "gold", label: "Gold (금)", ticker: "IAU", mode: "gold-legacy" },
    { id: "copper", label: "Copper (구리)", ticker: "CPER", mode: "generic" },
    { id: "btc", label: "Bitcoin (비트코인)", ticker: "BTC/USD", mode: "generic" },
  ],
};

const goldState: TrackerBundleState = {
  loading: false,
  error: null,
  errorStatus: null,
  registry: baseRegistry,
  detail: {
    snapshotId: "snap-story-001",
    id: "gold",
    mode: "gold-legacy",
    meta: {
      name: "Gold (금) · 합성 fixture",
      summary: "Storybook 검증용 합성 금 매크로 스냅샷입니다.",
      runbook: { limits: ["합성 데이터입니다."] },
    },
    status: {
      generated_at: "2026-12-31T00:00:00Z",
      spot: { price: 3500.5, price_as_of: "2026-12-31T00:00:00Z", fetched_at: "2026-12-31T00:00:10Z", status: "ok" },
      context: {
        composite: {
          score: 0.42,
          signal: "bullish",
          missing: [],
          axis_contributions: { real_yield: 0.2, dollar: -0.05, etf_confirmation: 0.17, structural_risk: 0.1 },
          inputs: { real_yield_10y: -0.3, dollar_index: 0.1, etf_flow_usd_mn: 0.5, central_bank_net_tonnes: 1.0, vix: -0.2 },
        },
      },
    },
    causal: {
      seriesKeys: { real: "real_yield_10y", gold: "gold_price" },
      edges: [{ source: "real", target: "gold", label: "기회비용" }],
    },
    decisions: [],
  },
  series: {
    snapshotId: "snap-story-001",
    project: "gold",
    series: {
      gold_price: {
        unit: "USD/oz",
        frequency: "일간",
        source: "합성 XAU/USD",
        points: [
          { time: "2026-12-01", value: 3420 },
          { time: "2026-12-15", value: 3480 },
          { time: "2026-12-31", value: 3500 },
        ],
      },
      real_yield_10y: {
        unit: "%",
        frequency: "일간",
        source: "합성 FRED DFII10",
        stale: true,
        points: [
          { time: "2026-12-01", value: 2.1 },
          { time: "2026-12-20", value: 2.0 },
        ],
      },
    },
  },
  scoreHistory: { snapshotId: "snap-story-001", project: "gold", snapshots: [], current_reference: { points: [] } },
  correlations: {
    snapshotId: "snap-story-001",
    project: "gold",
    status: "ready",
    pairs: [{ id: "real-gold", source: "real_yield_10y", target: "gold_price", correlation: -0.45, p_value: 0.02, n: 24 }],
  },
  goldRows: [
    {
      date: "2026-12-31",
      gold_price: 3500,
      gold_20d_pct: 0.02,
      real_yield_10y: 2.0,
      real_yield_20d_change_bp: -10,
      dollar_index: 122,
      dollar_20d_pct: -0.01,
      vix: 15,
      vix_20d_pct: 0,
      real_yield_z: -0.3,
      dollar_z: 0.1,
      vix_z: -0.2,
      gold_macro_score: 0.42,
    },
  ],
  modelComparison: null,
  refresh: noop,
};

const btcState: TrackerBundleState = {
  ...goldState,
  detail: {
    snapshotId: "snap-story-001",
    id: "btc",
    mode: "generic",
    meta: { name: "Bitcoin (비트코인) · 합성 fixture", summary: "BTC 모델 비교 및 범용 대시보드 스토리" },
    status: {
      as_of: "2026-12-31",
      scores: {
        proxy: { label: "단순 일간 점수 (S_daily)", score: 0.15, signal: "neutral" },
        composite: { label: "BTC 거시환경 온도계 (S_extended)", score: null, signal: null, missing: ["hy_oas"] },
      },
    },
    causal: { nodes: [], edges: [] },
    decisions: [],
  },
  goldRows: [],
  modelComparison: {
    snapshotId: "snap-story-001",
    project: "btc",
    status: "ready",
    primary_target: "향후 20 달력일 BTC 로그수익률",
    sample_audit: { common_dates_n: 120, common_start: "2026-01-01", common_end: "2026-12-01" },
    models_common_sample: {
      A_s_extended: {
        label: "Model A: S_extended",
        back_20d: { n: 120, r: 0.31, r2: 0.09, p_naive: 0.01, p_hac: 0.04, slope: 4.1 },
        fwd_20d: { n: 100, r: 0.05, r2: 0.002, p_naive: 0.4, p_hac: 0.7, slope: 0.6 },
        expanding_oos_fwd20: {
          n_oos: 50,
          model: { rmse: 12.1, mae: 9.2, hit_rate: 0.48 },
          baseline_zero: { rmse: 11.9, mae: 8.9, hit_rate: null },
          baseline_expanding_mean: { rmse: 12.0, mae: 9.0, hit_rate: null },
          oos_r2_vs_mean: -0.02,
        },
      },
    },
    caveats: ["합성 스토리 데이터입니다."],
  },
};

const meta: Meta<typeof TrackerWorkspaceView> = {
  title: "Pages/Trackers/TrackerWorkspace",
  component: TrackerWorkspaceView,
  parameters: { layout: "fullscreen" },
};

export default meta;
type Story = StoryObj<typeof TrackerWorkspaceView>;

export const GoldDefault: Story = {
  args: { projectId: "gold", isAuthenticated: true, state: goldState, initialTab: "flow" },
};

export const BtcModelComparison: Story = {
  args: { projectId: "btc", isAuthenticated: true, state: btcState, initialTab: "daily" },
};

export const StaleSources: Story = {
  args: { projectId: "gold", isAuthenticated: true, state: goldState, initialTab: "sources" },
};

export const EmptyUnauthenticated: Story = {
  args: { projectId: "gold", isAuthenticated: false, state: { ...goldState, detail: null, series: null }, initialTab: "flow" },
};

export const ErrorState: Story = {
  args: {
    projectId: "gold",
    isAuthenticated: true,
    state: { ...goldState, detail: null, error: "게시된 스냅샷을 찾을 수 없습니다.", errorStatus: 503 },
    initialTab: "flow",
  },
};

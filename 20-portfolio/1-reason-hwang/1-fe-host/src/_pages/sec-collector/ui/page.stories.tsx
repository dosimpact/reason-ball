import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fireEvent, fn, userEvent, waitFor, within } from "storybook/test";
import type { ApiTestExecutor } from "./ApiTesting";
import SecCollectorPage from "./page";
import { collectorServices, type CollectorServices } from "./useSecCollector";
import type { Company, Filing } from "../model/types";

const companies: Company[] = [{ cik: "0000320193", ticker: "AAPL", name: "Apple Inc.", sic: 3571, updatedAt: "2026-11-14T00:00:00Z" }, { cik: "0000789019", ticker: "MSFT", name: "Microsoft Corporation", sic: 7372, updatedAt: "2026-11-14T00:00:00Z" }];
const filings: Filing[] = [{ cik: "0000320193", accessionNo: "0000320193-26-000001", formType: "10-K", filingDate: "2026-10-30", reportDate: "2026-09-30", status: "downloaded", hasContent: true, parserStatus: "", errorMessage: null, retryCount: 0, filingUrl: "https://www.sec.gov/Archives/aapl.htm", updatedAt: "2026-11-14T00:00:00Z", documentSizeBytes: "1234" }, { cik: "0000789019", accessionNo: "0000789019-26-000002", formType: "10-K/A", filingDate: "2026-11-01", reportDate: "2026-06-30", status: "failed", hasContent: false, parserStatus: "", errorMessage: "다운로드 실패", retryCount: 1, filingUrl: "https://www.sec.gov/Archives/msft.htm", updatedAt: "2026-11-14T00:00:00Z" }];
function list<T>(items: T[], filters: { page: number; pageSize: number }) { return { filters, items, pagination: { page: filters.page, pageSize: filters.pageSize, totalItems: items.length, totalPages: items.length ? 1 : 0, hasNextPage: false } }; }
const fixture: CollectorServices = {
  ...collectorServices,
  fetchOverview: async () => ({
    companies: 3,
    tickerCompanies: 2,
    totalFilings: 5,
    contentFilings: 4,
    collectorFilings: { total: 2, content: 1, formTypes: ["10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "8-K/A"] },
    forms: [{ formType: "10-K", total: 1, content: 1 }, { formType: "10-K/A", total: 1, content: 0 }, { formType: "S-1", total: 3, content: 3 }],
    retrievedAt: "2026-11-14T00:00:00Z",
  }),
  fetchCompanies: async filters => { const { items, pagination } = list(companies.filter(company => !filters.q || `${company.name} ${company.ticker}`.toLowerCase().includes(filters.q.toLowerCase())), filters); return { items, pagination }; },
  fetchFilings: async filters => list(filings.filter(filing => (!filters.cik || filing.cik === filters.cik) && (!filters.status || filing.status === filters.status) && (!filters.formType || filing.formType === filters.formType) && (!filters.since || (filing.filingDate ?? "") >= filters.since) && (!filters.until || (filing.filingDate ?? "") <= filters.until) && (filters.hasContent === undefined || filing.hasContent === filters.hasContent)), filters),
  syncCompanies: fn(async () => ({ job: "companies:sync", correlationId: "test", requestedAt: "2026-11-14", syncedCount: 2 })),
  streamCollection: fn(async (_kind, _input, onEvent) => {
    onEvent({ type: "started", data: { startedAt: "2026-11-14" } });
    onEvent({ type: "progress", data: { phase: "metadata", processed: 1 } });
    await new Promise(resolve => setTimeout(resolve, 100));
    const result = { metadataProcessed: 1, documentsDownloaded: 1, failed: 0 };
    onEvent({ type: "completed", data: result });
    return { status: "completed" as const, result };
  }),
  streamFilingDownload: fn(async (_cik, accessionNo, onEvent) => {
    onEvent({ type: "started", data: { accessionNo } });
    const result = { accessionNo, downloaded: 1, failed: 0 };
    onEvent({ type: "completed", data: result });
    return { status: "completed" as const, result };
  }),
};
const meta = { title: "SEC Collector/Dashboard", component: SecCollectorPage, args: { services: fixture } } satisfies Meta<typeof SecCollectorPage>;
export default meta;
type Story = StoryObj<typeof meta>;
export const MetricScopes: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const metrics = within(canvas.getByRole("region", { name: "수집 현황" }));
    const body = within(canvasElement.ownerDocument.body);
    const targetHelp = metrics.getByRole("button", { name: "수집 대상 공시 집계 기준" });
    const contentHelp = metrics.getByRole("button", { name: "수집 대상 중 원문 보유 공시 집계 기준" });

    await expect(await metrics.findByText("1", { exact: true })).toBeVisible();
    await expect(metrics.getByRole("img", { name: /원문 보유율 50%/ })).toBeVisible();
    await expect(metrics.getByText("원문 보유 50%")).toBeVisible();
    await expect(metrics.getAllByText("2", { exact: true })).toHaveLength(2);
    await expect(metrics.queryByText("5", { exact: true })).not.toBeInTheDocument();
    await expect(metrics.queryByText("4", { exact: true })).not.toBeInTheDocument();
    await expect(metrics.getAllByRole("button", { name: /집계 기준$/ })).toHaveLength(4);

    await userEvent.click(targetHelp);
    const targetTooltip = await body.findByRole("tooltip");
    await expect(targetTooltip).toHaveTextContent("티커 보유 기업");
    await expect(targetTooltip).toHaveTextContent("10-K, 10-K/A, 10-Q, 10-Q/A, 8-K, 8-K/A");
    await expect(targetHelp).toHaveAccessibleDescription(/티커 보유 기업/);
    await userEvent.tab();
    await expect(contentHelp).toHaveFocus();
    await waitFor(() => expect(body.getByText(/비어 있지 않은 원문이 저장된/)).toBeVisible());
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(body.queryByRole("tooltip")).not.toBeInTheDocument());

    await userEvent.click(canvas.getByText("전체 공시 양식별 통계"));
    await expect(canvas.getByText("S-1: 메타데이터 3 / 원문 보유 3")).toBeVisible();
  },
};
export const NoCollectionTargets: Story = {
  args: {
    services: {
      ...fixture,
      fetchOverview: async () => {
        const overview = await fixture.fetchOverview();
        return {
          ...overview,
          collectorFilings: { ...overview.collectorFilings, total: 0, content: 0 },
        };
      },
    },
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const metrics = within(canvas.getByRole("region", { name: "수집 현황" }));

    await expect(await metrics.findByText("수집 대상 없음")).toBeVisible();
    await expect(metrics.queryByRole("img", { name: /원문 보유율/ })).not.toBeInTheDocument();
  },
};
export const OverviewAndDetail: Story = { play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  const expandApple = await canvas.findByRole("button", { name: "Apple Inc. (AAPL) 공시 펼치기" });
  await expect(canvas.getByRole("cell", { name: "AAPL 수집 대상 현황" })).toHaveTextContent("집계 미제공");
  await userEvent.click(expandApple);
  await expect(expandApple).toHaveAttribute("aria-expanded", "true");
  const appleFilings = within(await canvas.findByRole("table", { name: "Apple Inc. 공시" }));
  await expect(appleFilings.getByRole("cell", { name: "0000320193-26-000001" })).toBeVisible();
  const source = appleFilings.getByRole("link", { name: "원문 보기" });
  await expect(source).toHaveAttribute("target", "_blank");
  await expect(source).toHaveAttribute("rel", "noopener noreferrer");
} };
export const SelectedCollection: Story = { play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await waitFor(() => expect(canvas.getByRole("checkbox", { name: "일괄 수집 대상 AAPL" })).toBeVisible());
  await userEvent.click(canvas.getByRole("checkbox", { name: "일괄 수집 대상 AAPL" }));
  await userEvent.click(canvas.getByText("일괄 수집 작업"));
  await userEvent.click(canvas.getByRole("button", { name: "선택 기업 수집 준비" }));
  const confirmation = within(canvas.getByRole("region", { name: "수집 실행 확인" }));
  await expect(confirmation.getByRole("button", { name: "수집 시작" })).toBeDisabled();
  await expect(confirmation.getByText("최근 20년")).toBeVisible();
  await userEvent.click(confirmation.getByRole("checkbox", { name: "수집 대상과 기간을 확인했습니다." }));
  await userEvent.click(confirmation.getByRole("button", { name: "수집 시작" }));
  const recentRun = within(await canvas.findByRole("region", { name: "최근 수집 작업" }));
  await expect(recentRun.getByText("완료", { exact: true })).toBeVisible();
  await expect(recentRun.getByText(/대상: Apple Inc\./)).toBeVisible();
} };

export const CompanyActionsAndFilters: Story = { play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await waitFor(() => expect(canvas.getByRole("checkbox", { name: "일괄 수집 대상 AAPL" })).toBeVisible());
  await userEvent.click(canvas.getByRole("checkbox", { name: "일괄 수집 대상 AAPL" }));
  await expect(canvas.getByText("선택한 기업 1개")).toBeVisible();
  await userEvent.click(canvas.getByText("목록 확인"));
  await expect(canvas.getByRole("button", { name: "Apple Inc. 선택 해제" })).toBeVisible();
  await userEvent.click(canvas.getByRole("button", { name: /^선택 기업 수집$/ }));
  await expect(canvas.getByRole("button", { name: "선택 기업 수집 준비" })).toBeVisible();
  await userEvent.click(canvas.getAllByRole("button", { name: /공시 펼치기$/ })[0]);
  await waitFor(() => expect(canvas.getByRole("link", { name: "원문 보기" })).toBeVisible());
  await expect(canvas.getByRole("link", { name: "XBRL 보기" })).toHaveAttribute("href", "/sec-viewer?cik=0000320193&accessionNo=0000320193-26-000001");
  await userEvent.selectOptions(canvas.getByLabelText("원문 보유"), "false");
  await userEvent.click(canvas.getByRole("button", { name: "공시 검색" }));
  await waitFor(() => expect(canvas.getByText("공시가 없습니다.")).toBeVisible());
  await userEvent.click(canvas.getByRole("button", { name: "Apple Inc. 선택 해제" }));
  await expect(canvas.queryByText("선택한 기업 1개")).not.toBeInTheDocument();
} };
export const ConfirmationInvalidation: Story = { play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await waitFor(() => expect(canvas.getByRole("checkbox", { name: "일괄 수집 대상 AAPL" })).toBeVisible());
  await userEvent.click(canvas.getByRole("checkbox", { name: "일괄 수집 대상 AAPL" }));
  await userEvent.click(canvas.getByText("일괄 수집 작업"));
  await userEvent.click(canvas.getByRole("button", { name: "선택 기업 수집 준비" }));
  await userEvent.click(canvas.getByRole("checkbox", { name: "수집 대상과 기간을 확인했습니다." }));
  await userEvent.clear(canvas.getByLabelText("조회 기간(년)"));
  await userEvent.type(canvas.getByLabelText("조회 기간(년)"), "5");
  await expect(canvas.queryByRole("button", { name: "수집 시작" })).not.toBeInTheDocument();
  await userEvent.click(canvas.getByRole("button", { name: "선택 기업 수집 준비" }));
  await expect(canvas.getByText("최근 5년")).toBeVisible();
  await userEvent.click(canvas.getByRole("checkbox", { name: "일괄 수집 대상 AAPL" }));
  await expect(canvas.queryByRole("button", { name: "수집 시작" })).not.toBeInTheDocument();
} };
export const BulkConfirmation: Story = { play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await userEvent.click(canvas.getByText("일괄 수집 작업"));
  await userEvent.click(canvas.getByRole("button", { name: "전체 기업 수집 준비" }));
  await expect(canvas.getByText("전체 기업 수집 확인", { exact: true })).toBeVisible();
  await expect(canvas.getByRole("button", { name: "수집 시작" })).toBeDisabled();
} };
export const Empty: Story = { args: { services: { ...fixture, fetchCompanies: async filters => { const { items, pagination } = list([], filters); return { items, pagination }; }, fetchFilings: async filters => list([], filters) } } };
export const ApiFailure: Story = { args: { services: { ...fixture, fetchOverview: async () => { throw new Error("BFF 연결 실패"); } } }, play: async ({ canvasElement }) => { await waitFor(() => expect(within(canvasElement).getByRole("alert")).toHaveTextContent("BFF 연결 실패")); } };
export const ScopeAndFilterReset: Story = { play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await userEvent.click(await canvas.findByRole("button", { name: "Apple Inc. (AAPL) 공시 펼치기" }));
  await expect(await canvas.findByRole("table", { name: "Apple Inc. 공시" })).toBeVisible();
  await userEvent.type(canvas.getByLabelText("공시 양식"), "10-K");
  await userEvent.selectOptions(canvas.getByLabelText("원문 보유"), "true");
  await userEvent.click(canvas.getByRole("button", { name: "공시 검색" }));

  await userEvent.click(canvas.getByRole("button", { name: "Microsoft Corporation (MSFT) 공시 펼치기" }));
  await expect(canvas.queryByRole("table", { name: "Apple Inc. 공시" })).not.toBeInTheDocument();
  const microsoftFilings = await canvas.findByRole("table", { name: "Microsoft Corporation 공시" });
  await expect(microsoftFilings).toHaveTextContent("0000789019-26-000002");
  await expect(canvas.getByLabelText("공시 양식")).toHaveValue("");
  await expect(canvas.getByLabelText("원문 보유")).toHaveValue("");

  await userEvent.type(canvas.getByLabelText("공시 양식"), "10-Q");
  await userEvent.selectOptions(canvas.getByLabelText("원문 보유"), "true");
  await userEvent.click(canvas.getByRole("button", { name: "공시 검색" }));
  await expect(await canvas.findByText("공시가 없습니다.")).toBeVisible();
  await userEvent.click(canvas.getByRole("button", { name: "공시 조건 초기화" }));
  await expect(await canvas.findByRole("table", { name: "Microsoft Corporation 공시" })).toHaveTextContent("0000789019-26-000002");
  await expect(canvas.getByLabelText("공시 양식")).toHaveValue("");
  await expect(canvas.getByLabelText("원문 보유")).toHaveValue("");

  await userEvent.click(canvas.getByRole("button", { name: "Microsoft Corporation (MSFT) 공시 접기" }));
  await expect(canvas.queryByRole("table", { name: "Microsoft Corporation 공시" })).not.toBeInTheDocument();
} };

const apiExecutor = fn<ApiTestExecutor>(async (request, onEvent, signal) => {
  const isSse = request.url.includes("filing-sync-jobs");
  if (isSse) onEvent?.({ type: "started", data: { startedAt: "2026-11-14" } });
  await new Promise(resolve => setTimeout(resolve, 700));
  const invalid = request.url.includes("page=-1") || request.body?.includes('"years":"bad"');
  const bodyText = request.url.endsWith("/content") ? '<script>window.unsafe=true</script><h1>raw document</h1>' : invalid ? '{"message":"서버 입력 검증 오류"}' : '{"ok":true}';
  const events = isSse && !signal?.aborted ? [{ type: "completed", data: { ok: true } }] : [];
  events.forEach(event => onEvent?.(event));
  return { request, status: signal?.aborted ? null : invalid ? 400 : 200, statusText: invalid ? "Bad Request" : "OK", durationMs: 700, headers: { "content-type": request.url.endsWith("/content") ? "text/html" : isSse ? "text/event-stream" : "application/json" }, bodyText, events, outcome: signal?.aborted ? "aborted" : invalid ? "http-error" : "success" };
});
export const ApiRequestAndServerError: Story = { args: { apiExecutor }, play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await userEvent.click(canvas.getByRole("tab", { name: "API Testing" }));
  fireEvent.change(canvas.getByLabelText("page", { exact: true }), { target: { value: "-1" } });
  await userEvent.click(canvas.getByRole("button", { name: "Send 요청 보내기" }));
  await waitFor(() => expect(canvas.getByText("HTTP 400 Bad Request")).toBeVisible());
  await expect(canvas.getByTestId("api-response-body")).toHaveTextContent("서버 입력 검증 오류");
  await userEvent.selectOptions(canvas.getByLabelText("API 프리셋"), "selected-sync");
  fireEvent.change(canvas.getByLabelText("JSON Body"), { target: { value: '{"years":"bad"}' } });
  await expect(canvas.getByRole("button", { name: "Send 요청 보내기" })).toBeEnabled();
} };
export const ApiTabLockAndPersistence: Story = { args: { apiExecutor }, play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await userEvent.click(canvas.getByRole("tab", { name: "API Testing" }));
  await userEvent.click(canvas.getByRole("button", { name: "Send 요청 보내기" }));
  await userEvent.click(canvas.getByRole("tab", { name: "수집 관리" }));
  await expect(canvas.getByRole("button", { name: "기업 목록 동기화" })).toBeDisabled();
  await userEvent.click(canvas.getByRole("tab", { name: "API Testing" }));
  await waitFor(() => expect(canvas.getByText("HTTP 200 OK")).toBeVisible());
  await userEvent.click(canvas.getByRole("tab", { name: "수집 관리" }));
  await userEvent.click(canvas.getByRole("tab", { name: "API Testing" }));
  await expect(canvas.getByText("HTTP 200 OK")).toBeVisible();
} };
export const ApiBulkGuardAndRawText: Story = { args: { apiExecutor }, play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await userEvent.click(canvas.getByRole("tab", { name: "API Testing" }));
  await userEvent.selectOptions(canvas.getByLabelText("API 프리셋"), "all-sync");
  await expect(canvas.getByRole("button", { name: "Send 요청 보내기" })).toBeDisabled();
  await userEvent.click(canvas.getByRole("checkbox", { name: "전체 기업 수집 요청임을 확인했습니다." }));
  await expect(canvas.getByRole("button", { name: "Send 요청 보내기" })).toBeEnabled();
  await userEvent.selectOptions(canvas.getByLabelText("API 프리셋"), "content");
  await userEvent.type(canvas.getByLabelText("경로 CIK"), "0000320193");
  await userEvent.type(canvas.getByLabelText("경로 접수번호"), "0000320193-26-000001");
  await userEvent.click(canvas.getByRole("button", { name: "Send 요청 보내기" }));
  await waitFor(() => expect(canvas.getByTestId("api-response-body")).toHaveTextContent("<script>window.unsafe=true</script>"));
  await expect(canvas.queryByRole("heading", { name: "raw document" })).not.toBeInTheDocument();
} };

export const ApiStreamConnectionAbort: Story = { args: { apiExecutor }, play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await userEvent.click(canvas.getByRole("tab", { name: "API Testing" }));
  await userEvent.selectOptions(canvas.getByLabelText("API 프리셋"), "selected-sync");
  await userEvent.click(canvas.getByRole("button", { name: "Send 요청 보내기" }));
  await expect(canvas.getByText("started", { exact: true })).toBeVisible();
  await userEvent.click(canvas.getByRole("button", { name: "요청 연결 중단" }));
  await waitFor(() => expect(canvas.getByRole("button", { name: "Send 요청 보내기" })).toBeEnabled());
  await expect(canvas.getByText("요청 연결 중단", { exact: true })).toBeVisible();
} };


export const CompanyFilingCounts: Story = {
  args: { services: { ...fixture, fetchCompanies: async filters => ({
    items: [
      { ...companies[0], collectorFilings: { total: 275, content: 220 }, filingCounts: { total: 278, byFormType: [{ formType: "10-K", count: 21 }, { formType: "10-K/A", count: 1 }, { formType: "8-K", count: 253 }, { formType: "S-1", count: 3 }] } },
      { ...companies[1], collectorFilings: { total: 0, content: 0 }, filingCounts: { total: 0, byFormType: [] } },
    ],
    pagination: { page: filters.page, pageSize: filters.pageSize, totalItems: 2, totalPages: 1, hasNextPage: false },
  }) } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("cell", { name: "AAPL 수집 공시 전체" })).toHaveTextContent("278"));
    const breakdown = canvas.getByRole("cell", { name: "AAPL 양식별 수집" });
    await expect(breakdown).toHaveTextContent("10-K 21");
    await expect(breakdown).toHaveTextContent("10-K/A 1");
    await expect(breakdown).toHaveTextContent("8-K 253");
    await expect(breakdown).toHaveTextContent("S-1 3");
    const appleCoverage = within(canvas.getByRole("cell", { name: "AAPL 수집 대상 현황" }));
    await expect(appleCoverage.getByText("수집 대상 공시").nextElementSibling).toHaveTextContent(/^275$/);
    await expect(appleCoverage.getByText("수집 대상 중 원문 보유 공시").nextElementSibling).toHaveTextContent(/^220$/);
    await expect(appleCoverage.getByText("원문 보유율").nextElementSibling).toHaveTextContent(/^80%$/);
    await expect(canvas.getByRole("cell", { name: "MSFT 수집 공시 전체" })).toHaveTextContent("0");
    await expect(canvas.getByRole("cell", { name: "MSFT 양식별 수집" })).toHaveTextContent("수집 공시 없음");
    const microsoftCoverage = within(canvas.getByRole("cell", { name: "MSFT 수집 대상 현황" }));
    await expect(microsoftCoverage.getAllByText("0", { exact: true })).toHaveLength(2);
    await expect(microsoftCoverage.getByText("원문 보유율").nextElementSibling).toHaveTextContent(/^—$/);
    const appleRow = canvas.getByRole("cell", { name: "AAPL 수집 공시 전체" }).closest("tr")!;
    await userEvent.click(within(appleRow).getByRole("button", { name: /공시 펼치기/ }));
    await waitFor(() => expect(canvas.getByRole("table", { name: "Apple Inc. 공시" })).toBeVisible());
    await expect(canvas.getByRole("link", { name: "원문 보기" })).toBeVisible();
    await expect(canvas.getByRole("cell", { name: "AAPL 수집 공시 전체" })).toHaveTextContent("278");
  },
};

export const CompanyCoverageRounding: Story = {
  args: { services: { ...fixture, fetchCompanies: async filters => list([
    { ...companies[0], collectorFilings: { total: 1_001, content: 1_000 } },
    { ...companies[1], collectorFilings: { total: 1_001, content: 1 } },
  ], filters) } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const apple = within(await canvas.findByRole("cell", { name: "AAPL 수집 대상 현황" }));
    const microsoft = within(canvas.getByRole("cell", { name: "MSFT 수집 대상 현황" }));
    await expect(apple.getByText(">99.9%", { exact: true })).toBeVisible();
    await expect(microsoft.getByText("<0.1%", { exact: true })).toBeVisible();
  },
};

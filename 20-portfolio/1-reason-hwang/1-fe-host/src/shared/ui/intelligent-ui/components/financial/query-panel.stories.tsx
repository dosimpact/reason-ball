import { Renderer } from "@openuidev/react-lang";
import { useMemo } from "react";
import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";
import { library } from "../../library";
import type { IndicatorCatalog } from "./financial-schema";
import { QueryPanelPresentationContext } from "./query-panel";

function QueryExample({ failFirst = false, explicitControls = false }: { failFirst?: boolean; explicitControls?: boolean }) {
  const toolProvider = useMemo(() => {
    let calls = 0;
    return { example: async (args: Record<string, unknown>) => {
      calls += 1;
      await new Promise(resolve => setTimeout(resolve, 200));
      return { message: failFirst && calls <= 2 ? "조회 실패: 다시 시도해 주세요" : `${args.ticker} ${args.interval} ${args.count} 조회 ${calls}` };
    } };
  }, [failFirst]);
  const controls = 'Row([Input($ticker,"티커","text"),Select($interval,["1d","1wk"],"주기"),Select($count,["60","120","200"],"봉 수")],2)';
  const data = 'Text(data.message),Chart("line",[{date:"2026-11-16",value:1},{date:"2026-11-17",value:2}],"date",["value"])';
  const panel = explicitControls
    ? `QueryPanel([${data}],Action([@Run(data)]),[${controls}])`
    : `QueryPanel([Col([${controls},${data}],2)],Action([@Run(data)]))`;
  return <Renderer library={library} toolProvider={toolProvider} response={'$ticker = "AAPL"\n$interval = "1d"\n$count = "60"\ndata = Query("example", {ticker:$ticker,interval:$interval,count:$count}, {message:"준비 중"})\nroot = ' + panel} />;
}
const meta = { title: "OpenUI/QueryPanel", component: QueryExample } satisfies Meta<typeof QueryExample>;
export default meta;
type Story = StoryObj<typeof meta>;
export const RefreshAndArguments: Story = { play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  const refresh = canvas.getByRole("button", { name: "데이터 새로고침" });
  await waitFor(() => expect(canvas.getByText(/AAPL 1d 60 조회 \d+/)).toBeVisible());
  const initial = Number(canvas.getByText(/AAPL 1d 60 조회 \d+/).textContent?.match(/조회 (\d+)/)?.[1]);
  await userEvent.click(refresh);
  await expect(refresh).toBeDisabled();
  await waitFor(() => expect(canvas.getByText(`AAPL 1d 60 조회 ${initial + 1}`)).toBeVisible());
  await expect(refresh).toBeEnabled();
  await expect(canvas.getByLabelText("티커")).not.toBeVisible();
  await expect(canvasElement.querySelector(".iui-chart")).toBeVisible();
  const disclosure = canvas.getByText("조회 조건");
  await userEvent.click(disclosure);
  await expect(canvas.getByLabelText("티커")).toBeVisible();
  await userEvent.click(canvas.getByRole("combobox", { name: "주기" }));
  await userEvent.click(await within(canvasElement.ownerDocument.body).findByRole("option", { name: "1wk" }));
  await waitFor(() => expect(canvas.getByText(`AAPL 1wk 60 조회 ${initial + 2}`)).toBeVisible());
  await userEvent.click(canvas.getByRole("combobox", { name: "봉 수" }));
  await userEvent.click(await within(canvasElement.ownerDocument.body).findByRole("option", { name: "120" }));
  await waitFor(() => expect(canvas.getByText(`AAPL 1wk 120 조회 ${initial + 3}`)).toBeVisible());
  await expect(canvas.getByLabelText("티커")).toHaveValue("AAPL");
  await userEvent.click(disclosure);
  await expect(canvas.getByLabelText("주기")).not.toBeVisible();
  await expect(canvas.getByText(`AAPL 1wk 120 조회 ${initial + 3}`)).toBeVisible();
  await userEvent.click(disclosure);
  await expect(canvas.getByRole("combobox", { name: "주기" })).toHaveTextContent("1wk");
  await expect(canvas.getByRole("combobox", { name: "봉 수" })).toHaveTextContent("120");
  await expect(canvas.getByRole("region", { name: "데이터 조회" })).toContainElement(refresh);
  await userEvent.click(disclosure);
  await expect(canvasElement.querySelector(".iui-chart")).toBeVisible();
} };
export const ErrorRecovery: Story = { args: { failFirst: true }, play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await waitFor(() => expect(canvas.getByText("조회 실패: 다시 시도해 주세요")).toBeVisible());
  await userEvent.click(canvas.getByRole("button", { name: "데이터 새로고침" }));
  await waitFor(() => expect(canvas.getByText(/AAPL 1d 60 조회 \d+/)).toBeVisible());
} };

export const ExplicitControls: Story = { args: { explicitControls: true }, play: RefreshAndArguments.play };

const indicatorCatalog: IndicatorCatalog = {
  schemaVersion: 2,
  catalogVersion: "fixture",
  maxInstances: 40,
  maxVisiblePanels: 4,
  defaultInstances: [{ name: "SMA", parameters: { timeperiod: 20 } }],
  indicators: [{
    name: "SMA",
    label: "단순 이동평균",
    defaults: { timeperiod: 20 },
    parameters: { timeperiod: { default: 20, min: 2, max: 200, type: "integer" } },
    supportsSignal: false,
    panel: "price",
    series: [{ key: "sma", label: "SMA", unit: "price", display: "line" }],
  }],
};

function IndicatorQueryExample() {
  const toolProvider = useMemo(() => {
    const counts: Record<string, number> = {};
    return {
      chart: async ({ ticker, instances }: Record<string, unknown>) => {
        const tickerKey = String(ticker);
        counts[tickerKey] = (counts[tickerKey] ?? 0) + 1;
        const configuration = JSON.parse(String(instances)) as typeof indicatorCatalog.defaultInstances;
        return { message: `${tickerKey} · SMA ${configuration[0]?.parameters?.timeperiod} · 조회 ${counts[tickerKey]}` };
      },
      catalog: async () => indicatorCatalog,
    };
  }, []);
  const response = String.raw`$first = "[{\"name\":\"SMA\",\"parameters\":{\"timeperiod\":20}}]"
$second = "[{\"name\":\"SMA\",\"parameters\":{\"timeperiod\":30}}]"
catalog = Query("catalog", {}, null)
first = Query("chart", {ticker:"AAPL", instances:$first}, {message:"준비 중"})
second = Query("chart", {ticker:"MSFT", instances:$second}, {message:"준비 중"})
firstPanel = QueryPanel([Text(first.message)], Action([@Run(first)]), [], $first, catalog)
secondPanel = QueryPanel([Text(second.message)], Action([@Run(second)]), [], $second, catalog)
root = Col([firstPanel, secondPanel])`;
  return <Renderer library={library} toolProvider={toolProvider} response={response} />;
}

export const NativeIndicatorEditor: Story = {
  render: () => <IndicatorQueryExample />,
  play: async ({ canvasElement }) => {
    const [firstPanel, secondPanel] = within(canvasElement).getAllByRole("region", { name: "데이터 조회" });
    const first = within(firstPanel);
    const second = within(secondPanel);
    const initial = await first.findByText(/AAPL · SMA 20 · 조회 \d+/);
    const initialCalls = Number(initial.textContent?.match(/조회 (\d+)/)?.[1]);
    const secondInitial = (await second.findByText(/MSFT · SMA 30 · 조회 \d+/)).textContent!;
    await userEvent.click(first.getByText("조회 조건"));
    await userEvent.click(await first.findByText(/단순 이동평균 · timeperiod=20/));
    const period = first.getByRole("spinbutton", { name: /timeperiod/ });
    const apply = first.getByRole("button", { name: "지표 설정 적용 · 차트 조회" });
    await userEvent.clear(period);
    await userEvent.type(period, "1");
    await userEvent.click(apply);
    await expect(first.getByRole("alert")).toHaveTextContent("SMA timeperiod");
    await expect(initial).toBeVisible();
    await userEvent.clear(period);
    await userEvent.type(period, "25");
    await userEvent.click(first.getByRole("button", { name: "데이터 새로고침" }));
    await waitFor(() => expect(first.getByText(`AAPL · SMA 20 · 조회 ${initialCalls + 1}`)).toBeVisible());
    await userEvent.click(apply);
    await waitFor(() => expect(first.getByText(`AAPL · SMA 25 · 조회 ${initialCalls + 2}`)).toBeVisible());
    await expect(second.getByText(secondInitial)).toBeVisible();
  },
};

export const Embedded: Story = {
  args: { explicitControls: true },
  decorators: [(Story) => <QueryPanelPresentationContext.Provider value="embedded"><Story /></QueryPanelPresentationContext.Provider>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const panel = canvas.getByRole("region", { name: "데이터 조회" });
    const refresh = canvas.getByRole("button", { name: "데이터 새로고침" });
    await expect(panel).toHaveStyle({ borderTopWidth: "0px", paddingTop: "0px" });
    await expect(refresh).toHaveAttribute("data-slot", "button");
    await waitFor(() => expect(canvas.getByText(/AAPL 1d 60 조회 \d+/)).toBeVisible());
    const initial = canvas.getByText(/AAPL 1d 60 조회 \d+/).textContent;
    refresh.focus();
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(canvas.getByText(/AAPL 1d 60 조회 \d+/).textContent).not.toBe(initial));
    const disclosure = canvas.getByText("조회 조건");
    disclosure.focus();
    await expect(disclosure).toHaveFocus();
    await userEvent.click(disclosure);
    await expect(canvas.getByLabelText("티커")).toBeVisible();
    await userEvent.click(disclosure);
    await expect(canvas.getByLabelText("티커")).not.toBeVisible();
    await expect(canvasElement.querySelector(".iui-chart")).toBeVisible();
  },
};

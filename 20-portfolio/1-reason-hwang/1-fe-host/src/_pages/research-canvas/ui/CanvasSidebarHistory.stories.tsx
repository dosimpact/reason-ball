import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, within } from "storybook/test";
import { SidebarProvider } from "@/shared/ui/sidebar";
import { AppSidebar, SidebarSlot, SidebarSlotProvider } from "@/widgets/host-navigation";
import { CanvasOpening, CanvasSidebarHistory } from "./CanvasSidebarHistory";

const items = Array.from({ length: 20 }, (_, i) => ({
  id: String(i), threadId: String(i), title: `시장 분석 ${i + 1}`,
}));

function HistoryExample() {
  const [current, setCurrent] = useState("0");
  const [more, setMore] = useState(true);
  return <SidebarProvider>
    <SidebarSlotProvider>
      <AppSidebar showDevelopmentTools collapsible="none" className="h-96" />
      <SidebarSlot>
        <CanvasSidebarHistory items={more ? items : [...items, { id: "20", threadId: "20", title: "이전 대화" }]}
          current={current} disabled={false} loading={false} failed={false} hasMore={more}
          onMore={() => setMore(false)} onOpen={item => setCurrent(item.threadId)} />
      </SidebarSlot>
    </SidebarSlotProvider>
  </SidebarProvider>;
}

const meta = {
  title: "Research Canvas/Sidebar History",
  component: HistoryExample,
  parameters: { nextjs: { appDirectory: true, navigation: { pathname: "/research-canvas" } } },
} satisfies Meta<typeof HistoryExample>;
export default meta;

export const Conversations: StoryObj<typeof meta> = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const history = within(await canvas.findByRole("region", { name: "대화 기록" }));
    await expect(canvas.getByRole("button", { name: "개발 도구" })).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(history.getByRole("button", { name: "시장 분석 2" }));
    await expect(history.getByRole("button", { name: "시장 분석 2" })).toHaveAttribute("aria-current", "true");
  },
};

export const Opening: StoryObj<typeof meta> = {
  render: () => <CanvasOpening />,
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("status")).toHaveTextContent("대화를 불러오는 중…");
  },
};

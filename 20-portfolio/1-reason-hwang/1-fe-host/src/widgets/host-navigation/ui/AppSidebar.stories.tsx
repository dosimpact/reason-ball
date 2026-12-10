import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, within } from "storybook/test";
import { SidebarProvider } from "@/shared/ui/sidebar";
import { AppSidebar } from "./app-sidebar";

const meta = {
  title: "Host/Navigation",
  component: AppSidebar,
  args: { collapsible: "none", showDevelopmentTools: true },
  decorators: [Story => <SidebarProvider><Story /></SidebarProvider>],
  parameters: { viewport: { defaultViewport: "desktop" }, nextjs: { appDirectory: true, navigation: { pathname: "/open-ui/catalog" } } },
} satisfies Meta<typeof AppSidebar>;
export default meta;
type Story = StoryObj<typeof meta>;
export const Groups: Story = { args: { collapsible: "none" }, play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  for (const label of ["Remote Apps", "Operations", "AI Chat", "Debugging", "Generative UI"]) {
    await expect(canvas.getByText(label, { exact: true })).toBeVisible();
  }
  await expect(canvas.getByRole("link", { name: "리서치 캔버스" })).toHaveAttribute("href", "/research-canvas");
  const debugging = within(canvas.getByText("Debugging", { exact: true }).closest<HTMLElement>('[data-slot="sidebar-group"]')!);
  await expect(debugging.getAllByRole("link")).toHaveLength(2);
  await expect(debugging.getByRole("link", { name: "Langgraph dev chat" })).toHaveAttribute("href", "/langgraph-dev-chat");
  await expect(debugging.getByRole("link", { name: "FastAPI 채팅" })).toHaveAttribute("href", "/fastapi-chat");
  const aiChat = within(canvas.getByText("AI Chat", { exact: true }).closest<HTMLElement>('[data-slot="sidebar-group"]')!);
  await expect(aiChat.queryByRole("link", { name: "Langgraph dev chat" })).not.toBeInTheDocument();
  await expect(aiChat.queryByRole("link", { name: "FastAPI 채팅" })).not.toBeInTheDocument();
  await expect(aiChat.getAllByRole("link")).toHaveLength(1);
  await expect(aiChat.getByRole("link", { name: "Deep Agent Chat" })).toHaveAttribute("href", "/deep-agent-chat");
  await expect(canvas.getByRole("link", { name: "Todo" })).toHaveAttribute("href", "/remotes/todo");
  await expect(canvas.getByRole("link", { name: "OpenUI Lang Catalog" })).toHaveAttribute("data-active");
  await expect(canvas.getByRole("link", { name: "OpenUI Lang Catalog" })).toHaveAttribute("href", "/open-ui/catalog");
  await expect(canvas.getByRole("link", { name: "UI Demos" })).not.toHaveAttribute("data-active");
  await expect(canvas.getByRole("link", { name: "OpenUI Gallery" })).toHaveAttribute("href", "/open-ui/gallery");
} };

export const GalleryActive: Story = { args: { collapsible: "none" }, parameters: { nextjs: { appDirectory: true, navigation: { pathname: "/open-ui/gallery" } } }, play: async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await expect(canvas.getByRole("link", { name: "OpenUI Gallery" })).toHaveAttribute("data-active");
  await expect(canvas.getByRole("link", { name: "UI Demos" })).not.toHaveAttribute("data-active");
} };

export const ResearchCanvasActive: Story = {
  args: { collapsible: "none" },
  parameters: { nextjs: { appDirectory: true, navigation: { pathname: "/research-canvas" } } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: "리서치 캔버스" })).toHaveAttribute("aria-current", "page");
    const tools = canvas.getByRole("button", { name: "개발 도구" });
    await expect(tools).toHaveAttribute("aria-expanded", "false");
    await expect(canvas.queryByRole("link", { name: "Todo" })).not.toBeInTheDocument();
    await userEvent.click(tools);
    await expect(canvas.getByRole("link", { name: "Todo" })).toBeVisible();
    await userEvent.click(tools);
    await expect(canvas.queryByRole("link", { name: "Todo" })).not.toBeInTheDocument();
  },
};

export const PublicNavigation: Story = {
  args: { showDevelopmentTools: false },
  parameters: { nextjs: { appDirectory: true, navigation: { pathname: "/research-canvas" } } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByRole("link")).toHaveLength(1);
    await expect(canvas.getByRole("link", { name: "리서치 캔버스" })).toHaveAttribute("aria-current", "page");
    await expect(canvas.queryByRole("button", { name: "개발 도구" })).not.toBeInTheDocument();
  },
};

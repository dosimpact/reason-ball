import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fn, userEvent, within } from "storybook/test";
import { DeepAgentChatSidebar } from "./DeepAgentChatSidebar";
import "./deep-agent-chat.css";

const meta = {
  title: "Chat/DeepAgentChatSidebar",
  component: DeepAgentChatSidebar,
  decorators: [Story => <div className="deep-agent-chat-sidebar-story">
    <style>{".deep-agent-chat-sidebar-story .deep-agent-chat__sidebar { display: flex; }"}</style>
    <Story />
  </div>],
  args: {
    history: [{
      threadId: "saved",
      title: "이전 질문",
      graphId: "unified_chat_agent",
      updatedAt: "2026-12-10T10:00:00Z",
      status: "idle",
    }],
    historyLoading: false,
    historyError: null,
    busy: false,
    activeThreadId: "saved",
    onRefresh: fn(async () => {}),
    onNewChat: fn(),
    onOpenThread: fn(async () => {}),
  },
} satisfies Meta<typeof DeepAgentChatSidebar>;

export default meta;
type Story = StoryObj<typeof meta>;

export const SavedConversation: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const navigation = within(canvas.getByRole("navigation", { name: "대화 탐색" }));
    await expect(navigation.getByRole("button", { name: /이전 질문/ })).toHaveAttribute("aria-current", "true");
    await userEvent.click(navigation.getByRole("button", { name: "대화 기록 접기" }));
    await expect(navigation.queryByRole("button", { name: /이전 질문/ })).not.toBeInTheDocument();
    await userEvent.click(navigation.getByRole("button", { name: "새 대화" }));
    await expect(args.onNewChat).toHaveBeenCalledOnce();
    await userEvent.click(navigation.getByRole("button", { name: "대화 기록 펼치기" }));
    await userEvent.click(navigation.getByRole("button", { name: /이전 질문/ }));
    await expect(args.onOpenThread).toHaveBeenCalledWith("saved");
    await userEvent.click(navigation.getByRole("button", { name: "새로고침" }));
    await expect(args.onRefresh).toHaveBeenCalledOnce();
  },
};

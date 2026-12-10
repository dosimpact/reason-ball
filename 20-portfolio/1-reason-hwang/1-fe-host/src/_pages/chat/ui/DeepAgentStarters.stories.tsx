import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fn, userEvent, within } from "storybook/test";
import { AgentConversation } from "@/shared/ui/agent-conversation";
import { unifiedChatStarters } from "./DeepAgentStarters";

const meta = {
  title: "Chat/DeepAgentStarters",
  component: AgentConversation,
  parameters: { layout: "fullscreen" },
  args: {
    title: "Deep Agent Chat",
    externalHeader: true,
    starters: unifiedChatStarters,
    messages: [],
    onSend: fn(async () => {}),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    for (const starter of unifiedChatStarters) {
      await expect(await canvas.findByRole("button", { name: starter.displayText })).toBeVisible();
    }
    const [firstStarter] = unifiedChatStarters;
    await userEvent.click(canvas.getByRole("button", { name: firstStarter.displayText }));
    await expect(args.onSend).toHaveBeenCalledWith(firstStarter.prompt);
  },
} satisfies Meta<typeof AgentConversation>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Desktop: Story = {
  decorators: [Story => <div className="deep-agent-chat" style={{ width: 1000 }}><Story /></div>],
};

export const Mobile: Story = {
  decorators: [Story => <div className="deep-agent-chat" style={{ width: 390 }}><Story /></div>],
};

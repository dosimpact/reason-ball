import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";
import { OutputView } from "../OutputView";

const program = `root = Col([RichTextEditor($report, "보고서 본문")])
$report = {type: "doc", content: [{type: "heading", attrs: {level: 3}, content: [{type: "text", text: "실적 요약"}]}, {type: "paragraph", content: [{type: "text", text: "매출", marks: [{type: "bold"}]}, {type: "text", text: "이 증가했습니다."}]}]}`;

const meta = { title: "OpenUI/RichTextEditor", component: OutputView, args: { program } } satisfies Meta<typeof OutputView>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Editable: Story = {
  args: { onStateUpdate: fn() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const editor = await canvas.findByRole("textbox", { name: "보고서 본문" });
    await expect(within(editor).getByRole("heading", { level: 3 })).toHaveTextContent("실적 요약");
    await expect(editor.querySelector("p strong")).toHaveTextContent("매출");
    await userEvent.click(editor.querySelector("h3")!);
    await userEvent.click(canvas.getByRole("button", { name: "본문" }));
    await waitFor(() => expect(args.onStateUpdate).toHaveBeenLastCalledWith({
      $report: {
        type: "doc",
        content: [
          { type: "paragraph", content: [{ type: "text", text: "실적 요약" }] },
          { type: "paragraph", content: [{ type: "text", text: "매출", marks: [{ type: "bold" }] }, { type: "text", text: "이 증가했습니다." }] },
        ],
      },
    }));
    await expect(within(editor).queryByRole("heading")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "제목 3" }));
    await expect(within(editor).getByRole("heading", { level: 3 })).toHaveTextContent("실적 요약");
  },
};

export const ReadOnly: Story = {
  args: {
    readOnly: true,
    initialState: {
      $report: { type: "doc", content: [{ type: "paragraph", content: [{ type: "text", text: "저장된 보고서" }] }] },
    },
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const editor = await canvas.findByRole("textbox", { name: "보고서 본문" });
    await expect(editor).toHaveTextContent("저장된 보고서");
    await expect(editor).toHaveAttribute("contenteditable", "false");
    await expect(canvas.queryByRole("group", { name: "문서 서식" })).not.toBeInTheDocument();
  },
};


export const Empty: Story = {
  args: { program: 'root = Col([RichTextEditor($draft, "새 문서")])\n$draft = {type: "doc"}' },
  play: async ({ canvasElement }) => {
    const editor = await within(canvasElement).findByRole("textbox", { name: "새 문서" });
    await expect(editor).toHaveAttribute("contenteditable", "true");
    await expect(editor.querySelector("p")).toBeVisible();
  },
};

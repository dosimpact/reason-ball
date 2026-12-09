import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, within } from "storybook/test";
import { OutputView } from "../OutputView";

const program = `root = Col([RichTextEditor($report, "보고서 본문")])
$report = {type: "doc", content: [{type: "heading", attrs: {level: 3}, content: [{type: "text", text: "실적 요약"}]}, {type: "paragraph", content: [{type: "text", text: "매출", marks: [{type: "bold"}]}, {type: "text", text: "이 증가했습니다."}]}]}`;

const meta = { title: "OpenUI/RichTextEditor", component: OutputView, args: { program } } satisfies Meta<typeof OutputView>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Editable: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const editor = await canvas.findByRole("textbox", { name: "보고서 본문" });
    await expect(within(editor).getByRole("heading", { level: 3 })).toHaveTextContent("실적 요약");
    await expect(editor.querySelector("p strong")).toHaveTextContent("매출");
    editor.focus();
    await expect(editor).toHaveAttribute("contenteditable", "true");
    await expect(editor).toHaveFocus();
    await expect(canvas.queryByRole("group", { name: "문서 서식" })).not.toBeInTheDocument();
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

export const MarkdownImport: Story = {
  args: {
    readOnly: true,
    initialState: {
      $report: "# 실적 요약\n\n## 공시 근거\n\n**매출**과 *추이*를 [SEC 공시](https://www.sec.gov/)에서 확인합니다.\n"
        + "- 자료가 없는 분기는 제외합니다.\n[차단된 링크](data:text/html,unsafe)\n\n| 지표 | 값 |\n| --- | --- |\n| 매출 | 10 USD |",
    },
  },
  play: async ({ canvasElement }) => {
    const editor = await within(canvasElement).findByRole("textbox", { name: "보고서 본문" });
    const content = within(editor);
    await expect(content.getByRole("heading", { name: "실적 요약", level: 1 })).toBeVisible();
    await expect(content.getByRole("heading", { name: "공시 근거", level: 2 })).toBeVisible();
    await expect(editor.querySelector("strong")).toHaveTextContent("매출");
    await expect(editor.querySelector("em")).toHaveTextContent("추이");
    await expect(content.getByRole("link", { name: "SEC 공시" })).toHaveAttribute("href", "https://www.sec.gov/");
    await expect(content.queryByRole("link", { name: "차단된 링크" })).not.toBeInTheDocument();
    await expect(editor).toHaveTextContent("- 자료가 없는 분기는 제외합니다.");
    const table = within(content.getByRole("table"));
    await expect(table.getByRole("columnheader", { name: "지표" })).toBeVisible();
    await expect(table.getByRole("cell", { name: "10 USD" })).toBeVisible();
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

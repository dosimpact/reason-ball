import { useRef, useState } from "react";
import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, within } from "storybook/test";

import { Button } from "@/shared/ui/button";
import type { ResearchCanvasSkill } from "../api/research-canvas";
import { ResearchCanvasPromptInput } from "./ResearchCanvasPromptInput";
import "./research-canvas.css";

const skills: ResearchCanvasSkill[] = [
  { id: "compare-scenarios", label: "시나리오 비교", description: "조건별 차이를 정리합니다." },
  { id: "evidence-brief", label: "근거 브리핑", description: "결론과 출처를 연결합니다." },
  { id: "review-assumptions", label: "가정 점검", description: "주요 가정을 확인합니다." },
];

function PromptPreview({ initialSkills, disabled = false }: { initialSkills: ResearchCanvasSkill[]; disabled?: boolean }) {
  const [selected, setSelected] = useState(initialSkills);
  const [prompt, setPrompt] = useState("비용이 가장 낮은 시나리오를 찾아 주세요.");
  const inputRef = useRef<HTMLTextAreaElement>(null);

  return <form className="research-canvas-composer" onSubmit={event => event.preventDefault()}>
    <label htmlFor="research-canvas-question">분석 질문</label>
    <ResearchCanvasPromptInput inputRef={inputRef} disabled={disabled} selected={selected}
      onSelect={skill => setSelected(previous => [...previous, skill])}
      onRemove={id => setSelected(previous => previous.filter(skill => skill.id !== id))}
      prompt={prompt} onPromptChange={setPrompt} rows={2}
      footerAction={<Button type="submit" disabled={disabled}>보내기</Button>} />
  </form>;
}

const meta = {
  title: "Research Canvas/Prompt Input",
  component: PromptPreview,
  args: { initialSkills: skills },
  decorators: [Story => <div className="mx-auto max-w-xl"><Story /></div>],
} satisfies Meta<typeof PromptPreview>;

export default meta;
type Story = StoryObj<typeof meta>;

export const SelectedSkills: Story = {
  play: async ({ canvasElement, userEvent }) => {
    const canvas = within(canvasElement);
    const list = canvas.getByRole("list", { name: "선택한 스킬" });
    await expect(list.querySelectorAll(".research-canvas-skill-icon svg")).toHaveLength(3);
    await userEvent.click(canvas.getByRole("button", { name: "근거 브리핑 스킬 제거" }));
    await expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    const input = canvas.getByRole("textbox", { name: "분석 질문" });
    await expect(input.closest("form")).toHaveStyle({ borderTopWidth: "0px" });
    await expect(input.parentElement).toHaveStyle({ borderTopWidth: "1px" });
    await expect(input).toHaveStyle({ borderTopWidth: "0px" });
    await expect(input).toHaveFocus();
    await expect(input).toHaveValue("비용이 가장 낮은 시나리오를 찾아 주세요.");
  },
};

export const MobileDark: Story = {
  decorators: [Story => <div className="dark w-full max-w-[300px]"><Story /></div>],
  args: {
    disabled: true,
    initialSkills: [skills[0], {
      id: "new-catalog-skill",
      label: "분석기준과비교대상을검토하는이름이아주긴새로운스킬",
      description: "향후 추가될 스킬의 기본 아이콘을 표시합니다.",
    }],
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const list = canvas.getByRole("list", { name: "선택한 스킬" });
    const fallback = within(list).getAllByRole("listitem")[1];
    await expect(fallback.querySelector(".research-canvas-skill-icon svg")).toBeVisible();
    await expect(list.scrollWidth).toBeLessThanOrEqual(list.clientWidth);
    await expect(within(fallback).getByRole("button")).toBeDisabled();
  },
};

export const NarrowChat: Story = {
  decorators: [Story => <div className="research-canvas-chat-pane" style={{ width: 224 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const pane = canvasElement.querySelector(".research-canvas-chat-pane")!;
    await expect(pane.scrollWidth).toBe(pane.clientWidth);
    await expect(canvas.getByRole("button", { name: "보내기" })).toBeEnabled();
  },
};

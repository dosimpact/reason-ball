import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, within } from "storybook/test";
import { OutputView } from "./OutputView";

const program = `root = Col([card, drawing, table, action])
card = Card([Title("분석"), Row([Text("매출"), Badge("확정", "success")])])
drawing = Svg([G([Circle(5, 5, 3), SvgText("A", 5, 5)])], "0 0 10 10", 100)
table = Table(["분기"], [["Q1"]])
action = Button("확인")`;

const meta = {
  title: "OpenUI/Component Roots",
  component: OutputView,
  args: { program },
} satisfies Meta<typeof OutputView>;
export default meta;

export const RegisteredNames: StoryObj<typeof meta> = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const button = await canvas.findByRole("button", { name: "확인" });
    await expect(button).toHaveAttribute("data-openui-component", "Button");
    const root = button.parentElement!;
    await expect(root).toHaveAttribute("data-openui-component", "Col");
    await expect(Array.from(root.children, element => element.getAttribute("data-openui-component")))
      .toEqual(["Card", "Svg", "Table", "Button"]);
    await expect(canvas.getByRole("heading")).toHaveAttribute("data-openui-component", "Title");
    await expect(canvas.getByText("확정")).toHaveAttribute("data-openui-component", "Badge");
    await expect(canvas.getByText("매출").parentElement).toHaveAttribute("data-openui-component", "Row");
    await expect(root.querySelector("svg > g")).toHaveAttribute("data-openui-component", "G");
    await expect(root.querySelector("svg > g > circle")).toHaveAttribute("data-openui-component", "Circle");
    await expect(root.querySelector("svg > g > text")).toHaveAttribute("data-openui-component", "SvgText");
  },
};

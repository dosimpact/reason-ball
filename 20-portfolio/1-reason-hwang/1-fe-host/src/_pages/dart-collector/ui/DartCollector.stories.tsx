import type { Meta, StoryObj } from "@storybook/nextjs-vite";
import { expect, userEvent, within } from "storybook/test";
import DartCollectorPage from "./page";

const meta = { title: "DART/Collector", component: DartCollectorPage } satisfies Meta<typeof DartCollectorPage>;
export default meta;

export const NarrowResult: StoryObj<typeof meta> = {
  decorators: [Story => <div style={{ width: 300 }}><Story /></div>],
  beforeEach: () => {
    const original = window.fetch;
    window.fetch = (input, init) => String(input).includes("/api/dart/list.json")
      ? Promise.resolve(Response.json({ status: "000", list: [] }))
      : original(input, init);
    return () => { window.fetch = original; };
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(canvas.getByLabelText("API 프리셋"), "filings");
    await userEvent.click(canvas.getByRole("button", { name: /요청 보내기/ }));
    await expect(await canvas.findByTestId("dart-response-body")).toHaveTextContent("000");
    const section = canvas.getByRole("region", { name: "DART 응답" });
    for (const label of ["전송 요청 복사", "응답 복사"]) {
      const action = within(section).getByRole("button", { name: label });
      await expect(action).toBeEnabled();
      await expect(action.getBoundingClientRect().right).toBeLessThanOrEqual(section.getBoundingClientRect().right);
    }
  },
};

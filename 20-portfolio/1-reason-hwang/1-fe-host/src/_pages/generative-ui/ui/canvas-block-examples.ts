import { researchCanvasExamples } from "@/shared/ui/intelligent-ui-data";

export const canvasBlockExamples = researchCanvasExamples.filter(({ id }) =>
  id !== "research-canvas-sec" && id !== "research-canvas-fred",
);

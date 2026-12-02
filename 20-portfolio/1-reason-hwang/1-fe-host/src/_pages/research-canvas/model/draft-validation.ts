import { z } from "zod/v4";
import { MAX_RESEARCH_CANVAS_BLOCKS, researchCanvasPatchEvent } from "@/shared/lib/research-canvas-snapshot";
import { canvasStatements, indexCanvasProgram, materializeCanvas, validateCanvasBlockStructure } from "./canvas-program";
import { indexInlineProgram, mergeCanvasPatch, validateCanvasProgram } from "./incremental-editing";
import { researchCanvasDocument } from "./research-canvas";

const draftRequest = z.discriminatedUnion("mode", [
  z.object({ mode: z.literal("validate"), document: researchCanvasDocument }),
  z.object({
    mode: z.literal("commit"),
    document: researchCanvasDocument,
    patches: z.array(researchCanvasPatchEvent).max(MAX_RESEARCH_CANVAS_BLOCKS),
    selectedIds: z.array(z.string()).max(8),
    turn: researchCanvasDocument.shape.conversation.element,
  }),
]);

export function processResearchCanvasDraft(input: unknown) {
  const request = draftRequest.parse(input);
  const { document } = request;
  if (request.mode === "validate") {
    if (!document.program && !document.blocks.length) return document;
    const snapshot = materializeCanvas(document);
    if (!snapshot.program) throw new Error("캔버스 프로그램이 필요합니다.");
    validateCanvasProgram(snapshot.program);
    validateCanvasBlockStructure(snapshot.program);
    const indexed = indexCanvasProgram(snapshot, snapshot.program);
    return researchCanvasDocument.parse({ ...document, ...indexed });
  }

  const { patches, selectedIds, turn } = request;
  if (!turn.id || turn.status !== "complete" || document.conversation.some(existing => existing.id === turn.id)) {
    throw new Error("완료된 실행을 캔버스에 기록할 수 없습니다.");
  }
  if (turn.inlineChatProgram) indexInlineProgram(turn.inlineChatProgram);
  let snapshot = materializeCanvas(document);
  const selected = new Set(selectedIds);
  const editTargets = patches[0]?.selectedIds ?? [];
  const changed = new Set<string>();
  for (const patch of patches) {
    const targets = patch.selectedIds ?? [];
    if (targets.length !== editTargets.length || targets.some(id => !selected.has(id) || !editTargets.includes(id))) {
      throw new Error("요청한 선택 범위와 수정 결과가 일치하지 않습니다.");
    }
    for (const declaration of canvasStatements(patch.program).keys()) changed.add(declaration);
    snapshot = mergeCanvasPatch(snapshot, patch, targets);
  }
  if (editTargets.some(id => !snapshot.blocks.some(block => block.id === id && block.declaration && changed.has(block.declaration)))) {
    throw new Error("편집 대상 블록 전체의 수정 결과를 받지 못했습니다.");
  }
  return researchCanvasDocument.parse({ ...document, ...(patches.length ? snapshot : {}), conversation: [...document.conversation, turn] });
}

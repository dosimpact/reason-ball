import { z } from "zod/v4";
import { MAX_RESEARCH_CANVAS_BLOCKS, researchCanvasBlockDraft, researchCanvasPatchEvent } from "@/shared/lib/research-canvas-snapshot";
import {
  canvasStatements, indexCanvasProgram, materializeCanvas, moveCanvasBlock, moveCanvasBlockOneStep,
  removeCanvasBlock, validateCanvasBlockStructure,
} from "./canvas-program";
import { indexInlineProgram, mergeCanvasPatch, validateCanvasProgram } from "./incremental-editing";
import { researchCanvasDocument, type Snapshot } from "./research-canvas";

const blockId = researchCanvasBlockDraft.shape.id;
const canvasOperation = z.union([
  z.strictObject({ kind: z.literal("move"), blockId, direction: z.enum(["up", "down"]) }),
  z.strictObject({ kind: z.literal("move"), blockId, targetId: blockId, position: z.enum(["before", "after", "inside"]) }),
  z.strictObject({ kind: z.literal("delete"), blockIds: z.array(blockId).min(1).max(8) }),
]);

const draftRequest = z.discriminatedUnion("mode", [
  z.object({ mode: z.literal("validate"), document: researchCanvasDocument }),
  z.object({
    mode: z.literal("commit"),
    document: researchCanvasDocument,
    patches: z.array(researchCanvasPatchEvent).max(MAX_RESEARCH_CANVAS_BLOCKS),
    selectedIds: z.array(z.string()).max(8),
    operation: canvasOperation.optional(),
    turn: researchCanvasDocument.shape.conversation.element,
  }),
]);

function applyCanvasOperation(snapshot: Snapshot, selectedIds: string[], operation: z.infer<typeof canvasOperation>) {
  const sources = operation.kind === "move" ? [operation.blockId] : operation.blockIds;
  const known = new Map(snapshot.blocks.map(block => [block.id, block]));
  const selected = new Set(selectedIds);
  if (selected.size !== selectedIds.length || new Set(sources).size !== sources.length
    || sources.length !== selected.size || sources.some(id => !selected.has(id) || !known.has(id))
    || ("targetId" in operation && !known.has(operation.targetId))) {
    throw new Error("요청한 선택 범위와 수정 결과가 일치하지 않습니다.");
  }

  if (operation.kind === "delete") {
    const next = sources.reduce(removeCanvasBlock, snapshot);
    if (sources.some(id => next.blocks.some(block => block.id === id))) {
      throw new Error("선택한 블록 전체를 삭제할 수 없습니다.");
    }
    return { snapshot: next, answer: `선택한 블록 ${sources.length}개를 삭제했습니다.` };
  }

  const { blockId } = operation;
  if (known.get(blockId)?.pinned) {
    return { snapshot, answer: "고정된 블록을 옮기려면 먼저 고정을 해제해 주세요." };
  }
  const next = "direction" in operation
    ? moveCanvasBlockOneStep(snapshot, blockId, operation.direction)
    : moveCanvasBlock(snapshot, blockId, operation.targetId, operation.position);
  const answer = next === snapshot ? "이 위치에서는 선택한 블록을 옮길 수 없습니다." : "선택한 블록을 옮겼습니다.";
  return { snapshot: next, answer };
}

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

  const { operation, patches, selectedIds, turn } = request;
  if (!turn.id || turn.status !== "complete" || document.conversation.some(existing => existing.id === turn.id)) {
    throw new Error("완료된 실행을 캔버스에 기록할 수 없습니다.");
  }
  let snapshot = materializeCanvas(document);
  if (operation) {
    if (patches.length || turn.inlineChatProgram) throw new Error("블록 배치 작업은 한 번에 하나씩 적용해야 합니다.");
    const result = applyCanvasOperation(snapshot, selectedIds, operation);
    const changed = result.snapshot !== snapshot;
    if (changed) validateCanvasProgram(result.snapshot.program ?? "");
    return researchCanvasDocument.parse({
      ...document, ...(changed ? result.snapshot : {}), conversation: [...document.conversation, { ...turn, answer: result.answer }],
    });
  }

  if (turn.inlineChatProgram) indexInlineProgram(turn.inlineChatProgram);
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

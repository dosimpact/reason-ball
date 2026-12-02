import { z } from "zod/v4";
import { MAX_RESEARCH_CANVAS_BLOCKS, researchCanvasBlockDraft, researchCanvasPatchEvent } from "@/shared/lib/research-canvas-snapshot";
import {
  canvasStatements, canNestCanvasBlock, indexCanvasProgram, materializeCanvas, moveCanvasBlock, moveCanvasBlockOneStep,
  removeCanvasBlock, validateCanvasBlockStructure,
} from "./canvas-program";
import { indexInlineProgram, mergeCanvasPatch, validateCanvasProgram } from "./incremental-editing";
import { researchCanvasDocument, researchCanvasSnapshot, type Snapshot } from "./research-canvas";

const blockId = researchCanvasBlockDraft.shape.id;
const position = z.enum(["before", "after", "inside"]);
const placement = z.strictObject({ targetId: blockId, position });
const patchList = z.array(researchCanvasPatchEvent).max(MAX_RESEARCH_CANVAS_BLOCKS);
const canvasOperation = z.union([
  z.strictObject({ kind: z.literal("move"), blockId, direction: z.enum(["up", "down"]) }),
  z.strictObject({ kind: z.literal("move"), blockId, ...placement.shape }),
  z.strictObject({ kind: z.literal("delete"), blockIds: z.array(blockId).min(1).max(8) }),
]);
const draftEdit = z.union([
  z.strictObject({ kind: z.literal("create"), patches: patchList.min(1), placement: placement.optional() }),
  z.strictObject({ kind: z.literal("update"), patches: patchList.min(1) }),
  canvasOperation,
]);

const draftRequest = z.discriminatedUnion("mode", [
  z.object({ mode: z.literal("validate"), document: researchCanvasDocument }),
  z.strictObject({
    mode: z.literal("stage"),
    document: researchCanvasDocument,
    selectedIds: z.array(blockId).max(8),
    edits: z.array(draftEdit).min(1).max(MAX_RESEARCH_CANVAS_BLOCKS),
  }),
  z.object({
    mode: z.literal("commit"),
    document: researchCanvasDocument,
    patches: patchList,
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

function validateSnapshot(snapshot: Snapshot) {
  if (!snapshot.program) throw new Error("캔버스 프로그램이 필요합니다.");
  validateCanvasProgram(snapshot.program);
  validateCanvasBlockStructure(snapshot.program);
  return indexCanvasProgram(snapshot, snapshot.program);
}

function applyCanvasPatches(snapshot: Snapshot, selected: ReadonlySet<string>, patches: z.infer<typeof patchList>) {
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
  return snapshot;
}

function placeCreatedBlocks(snapshot: Snapshot, ids: string[], { targetId, position }: z.infer<typeof placement>) {
  if (position === "inside" && !canNestCanvasBlock(snapshot, targetId)) {
    throw new Error("이 블록은 다른 블록을 포함할 수 없습니다.");
  }
  // Inserting repeatedly after the same anchor reverses the insert order.
  const ordered = position === "after" ? ids.toReversed() : ids;
  return ordered.reduce((current, id) => moveCanvasBlock(current, id, targetId, position), snapshot);
}

function applyStagedEdit(snapshot: Snapshot, selected: Set<string>, edit: z.infer<typeof draftEdit>): Snapshot {
  if (edit.kind === "move" || edit.kind === "delete") {
    const sources = edit.kind === "move" ? [edit.blockId] : edit.blockIds;
    if (sources.some(id => !selected.has(id))) {
      throw new Error("요청한 선택 범위와 수정 결과가 일치하지 않습니다.");
    }
    const result = applyCanvasOperation(snapshot, sources, edit);
    if (result.snapshot === snapshot) throw new Error(result.answer);
    return validateSnapshot(result.snapshot);
  }

  const hasTargets = !!edit.patches[0].selectedIds?.length;
  if (hasTargets !== (edit.kind === "update")) {
    throw new Error("요청한 선택 범위와 수정 결과가 일치하지 않습니다.");
  }
  const next = applyCanvasPatches(snapshot, selected, edit.patches);
  if (edit.kind === "update") {
    const previous = researchCanvasSnapshot.parse(snapshot);
    if (next.program === previous.program && JSON.stringify(next.blocks) === JSON.stringify(previous.blocks)) {
      throw new Error("선택한 블록에 변경 사항이 없습니다.");
    }
    return next;
  }

  const existing = new Set(snapshot.blocks.map(block => block.id));
  const added = next.blocks.filter(block => !existing.has(block.id));
  const topLevel = added.filter(block => !block.parentId).map(block => block.id);
  if (!topLevel.length) throw new Error("새로 추가된 블록을 찾을 수 없습니다.");
  if (edit.placement && !existing.has(edit.placement.targetId)) {
    throw new Error("요청한 배치 위치를 찾을 수 없습니다.");
  }
  for (const block of added) selected.add(block.id);
  return edit.placement ? validateSnapshot(placeCreatedBlocks(next, topLevel, edit.placement)) : next;
}

export function processResearchCanvasDraft(input: unknown) {
  const request = draftRequest.parse(input);
  const { document } = request;
  if (request.mode === "validate") {
    if (!document.program && !document.blocks.length) return document;
    return researchCanvasDocument.parse({ ...document, ...validateSnapshot(materializeCanvas(document)) });
  }

  const selected = new Set(request.selectedIds);
  if (request.mode === "stage") {
    const snapshot = validateSnapshot(materializeCanvas(document));
    const known = new Set(snapshot.blocks.map(block => block.id));
    if (selected.size !== request.selectedIds.length || request.selectedIds.some(id => !known.has(id))) {
      throw new Error("요청한 선택 범위와 수정 결과가 일치하지 않습니다.");
    }
    const staged = request.edits.reduce((current, edit) => applyStagedEdit(current, selected, edit), snapshot);
    return researchCanvasDocument.parse({ ...document, ...staged });
  }

  const { operation, patches, selectedIds, turn } = request;
  if (!turn.id || turn.status !== "complete" || document.conversation.some(existing => existing.id === turn.id)) {
    throw new Error("완료된 실행을 캔버스에 기록할 수 없습니다.");
  }
  const snapshot = materializeCanvas(document);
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
  const merged = applyCanvasPatches(snapshot, selected, patches);
  return researchCanvasDocument.parse({ ...document, ...(patches.length ? merged : {}), conversation: [...document.conversation, turn] });
}

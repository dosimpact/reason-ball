import { createParser, mergeStatements, parseExpression, split, tokenize, walkAST } from "@openuidev/lang-core";
import { OpenuiSystemPromptSpec, savedOpenuiSchema } from "@/shared/config";
import type { CanvasPatch } from "../api/research-canvas";
import {
  appendCanvasReferences, canNestCanvasBlock, canonicalCanvasSnapshot, canvasStatements, childSlots, extractBlockProgram, indexCanvasProgram, richTextEditorBinding,
  materializeCanvas, rewriteCanvasReferences, validateCanvasObjectKeys,
} from "./canvas-program";
import { researchCanvasSnapshot, type Snapshot } from "./research-canvas";

const parser = createParser(savedOpenuiSchema, OpenuiSystemPromptSpec.root);
const emptyProgram = "root = Col([])";
const blockPlacementChanged = "이 요청의 범위를 벗어난 블록 배치 변경이 감지되었습니다.";

export function validateCanvasProgram(program: string) {
  const declarations = canvasStatements(program);
  validateCanvasObjectKeys(declarations.values());
  const parsed = parser.parse(program);
  if (!parsed.root || parsed.meta.incomplete || parsed.meta.unresolved.length || parsed.meta.errors.length
      || parsed.mutationStatements.length || parsed.meta.statementCount !== declarations.size) {
    throw new Error("OpenUI 화면 형식 검증에 실패했습니다.");
  }
  return parsed;
}

function assertPreviousBlocks(before: Snapshot, after: Snapshot) {
  const existing = new Set(before.blocks.map(block => block.id));
  const positions = after.blocks.filter(block => existing.has(block.id));
  if (before.blocks.length !== positions.length || before.blocks.some((block, index) => {
    return block.id !== positions[index].id || block.parentId !== positions[index].parentId;
  })) {
    throw new Error(blockPlacementChanged);
  }
}

function assertAppendedRoot(previous: string, next: string) {
  const before = parseExpression(tokenize(previous));
  const after = parseExpression(tokenize(next));
  if (before.k !== "Comp" || after.k !== "Comp" || before.name !== after.name) {
    throw new Error("새 블록은 기존 캔버스 루트에 추가해야 합니다.");
  }
  const slot = childSlots(previous)[0]?.index;
  const children = slot === undefined ? undefined : before.args[slot];
  const updatedChildren = slot === undefined ? undefined : after.args[slot];
  if (children?.k !== "Arr" || updatedChildren?.k !== "Arr"
      || JSON.stringify(children.els) !== JSON.stringify(updatedChildren.els.slice(0, children.els.length))
      || JSON.stringify(before.args.filter((_, index) => index !== slot))
        !== JSON.stringify(after.args.filter((_, index) => index !== slot))) {
    throw new Error("새 블록을 추가할 때 기존 캔버스 구성을 유지해야 합니다.");
  }
}

function countBindingReferences(program: Map<string, string>, binding: string) {
  let count = 0;
  for (const expression of program.values()) {
    walkAST(parseExpression(tokenize(expression)), node => {
      if (node.k === "StateRef" && node.n === binding) count++;
    });
  }
  return count;
}

function mergeEditorState(before: Snapshot, patch: CanvasPatch, targets: Map<string, string>, existing: Map<string, string>, merged: Map<string, string>) {
  if (!patch.state || !Object.keys(patch.state).length) return {};
  for (const binding of Object.keys(patch.state)) {
    const owner = [...targets.keys()].find(name => richTextEditorBinding(existing.get(name) ?? "") === binding);
    if (!owner || richTextEditorBinding(merged.get(owner) ?? "") !== binding || !existing.has(binding)
        || countBindingReferences(existing, binding) !== 1 || countBindingReferences(merged, binding) !== 1) {
      throw new Error("편집 대상에 전용으로 연결된 문서 상태만 수정할 수 있습니다.");
    }
  }
  return { state: { ...before.state, ...patch.state } };
}

export function mergeCanvasPatch(snapshot: Snapshot, patch: CanvasPatch, targetIds: string[]): Snapshot {
  const before = materializeCanvas(canonicalCanvasSnapshot(snapshot));
  const existing = canvasStatements(before.program ?? emptyProgram);
  const changes = canvasStatements(patch.program);
  if (!changes.size || changes.size !== split(tokenize(patch.program)).length) {
    throw new Error("패치에 중복되거나 잘못된 OpenUI 선언이 있습니다.");
  }
  const targets = new Set(targetIds);
  const allowed = new Map(before.blocks.filter(block => block.declaration && targets.has(block.id))
    .map(block => [block.declaration!, block.id]));
  if (patch.selectedIds && (new Set(patch.selectedIds).size !== patch.selectedIds.length
      || patch.selectedIds.some(id => !targets.has(id)))) {
    throw new Error("패치의 편집 대상과 수정 결과가 일치하지 않습니다.");
  }
  for (const name of changes.keys()) {
    if (targets.size ? !allowed.has(name) : existing.has(name) && name !== "root") {
      throw new Error("수정 대상으로 지정하지 않은 OpenUI 선언이 있습니다.");
    }
  }
  const root = changes.get("root");
  if (root && before.blocks.length) assertAppendedRoot(existing.get("root") ?? emptyProgram, root);

  const program = mergeStatements(before.program ?? emptyProgram, patch.program);
  validateCanvasProgram(program);
  const merged = canvasStatements(program);
  for (const [name, expression] of changes) {
    if (merged.get(name) !== expression) throw new Error("수정 결과에 연결되지 않은 OpenUI 선언이 있습니다.");
  }
  // The inline normalizer can reuse a name pruned by the merge. Reject the removed
  // declaration before indexing so a new inline child cannot inherit the old ID.
  if (before.blocks.some(block => block.declaration && !merged.has(block.declaration))) {
    throw new Error(blockPlacementChanged);
  }
  const metadata = new Map(patch.blocks?.filter(block => changes.has(block.statement)).map(({ statement, ...block }) => [statement, block]));
  const next = indexCanvasProgram(before, program, metadata);
  assertPreviousBlocks(before, next);
  if (targets.size) {
    const existingIds = new Set(before.blocks.map(block => block.id));
    const byId = new Map(next.blocks.map(block => [block.id, block]));
    for (const block of next.blocks.filter(block => !existingIds.has(block.id))) {
      let parent = block.parentId ? byId.get(block.parentId) : undefined;
      while (parent && !targets.has(parent.id)) parent = parent.parentId ? byId.get(parent.parentId) : undefined;
      if (!parent) throw new Error("새 블록은 별도의 추가 작업으로 만들어야 합니다.");
    }
  }

  return canonicalCanvasSnapshot(researchCanvasSnapshot.parse({
    ...next,
    ...mergeEditorState(before, patch, allowed, existing, merged),
  }));
}

export function inlineProgramIncludesAnswer(program: string, answer: string): boolean {
  const text = answer.trim();
  for (const statement of canvasStatements(program).values()) {
    let found = false;
    walkAST(parseExpression(tokenize(statement)), expression => {
      if (expression.k !== "Comp" || !["Markdown", "Text"].includes(expression.name)) return;
      const [content] = expression.args;
      if (content?.k === "Str" && content.v.trim() === text) found = true;
    });
    if (found) return true;
  }
  return false;
}

export function indexInlineProgram(program: string): Snapshot {
  validateCanvasProgram(program);
  return indexCanvasProgram({ blocks: [] }, program);
}

export function pinInlineBlock(snapshot: Snapshot, inline: Snapshot, id: string, state: Snapshot["state"], parentId?: string): Snapshot {
  const before = materializeCanvas(canonicalCanvasSnapshot(snapshot));
  if (parentId !== undefined && !canNestCanvasBlock(before, parentId)) {
    throw new Error("이 블록은 다른 블록을 포함할 수 없습니다.");
  }
  const selected = inline.blocks.find(block => block.id === id);
  if (!selected?.declaration) throw new Error("추가할 블록을 찾을 수 없습니다.");
  const base = before.program ?? emptyProgram;
  const existing = canvasStatements(base);
  const imported = extractBlockProgram(inline, id);
  const dependencies = canvasStatements(imported);
  dependencies.delete("root");

  const defaults = validateCanvasProgram(base).stateDeclarations;
  const inlineDefaults = validateCanvasProgram(imported).stateDeclarations;
  const bindings = new Set(["$ticker", "$period"]);
  const reused = new Set([...bindings].filter(name => Object.hasOwn(defaults, name)
    && Object.hasOwn(inlineDefaults, name) && typeof defaults[name] === typeof inlineDefaults[name]));
  const occupied = new Set([...existing.keys(), ...dependencies.keys()]);
  const names = new Map<string, string>();
  for (const name of dependencies.keys()) {
    if (!existing.has(name) || reused.has(name)) continue;
    let suffix = 2;
    while (occupied.has(`${name}_${suffix}`)) suffix++;
    const fresh = `${name}_${suffix}`;
    occupied.add(fresh);
    names.set(name, fresh);
  }
  for (const [name, expression] of dependencies) {
    if (reused.has(name)) continue;
    if (!/^Query\s*\(/.test(expression) || !names.has(name)) continue;
    // A Query can be reused only when its fully rewritten arguments are identical.
    const rewritten = parseExpression(tokenize(rewriteCanvasReferences(expression, names)));
    const current = parseExpression(tokenize(existing.get(name)!));
    if (JSON.stringify(rewritten) === JSON.stringify(current)) {
      names.delete(name);
      reused.add(name);
    }
  }
  const importedSource = [...dependencies].filter(([name]) => !reused.has(name))
    .map(([name, expression]) => `${names.get(name) ?? name} = ${rewriteCanvasReferences(expression, names)}`);
  const source = [base, ...importedSource].join("\n");
  const parent = before.blocks.find(block => block.id === parentId);
  const program = appendCanvasReferences(source, parent?.declaration, [names.get(selected.declaration) ?? selected.declaration]);
  validateCanvasProgram(program);

  const combinedState = { ...before.state };
  for (const [name, value] of Object.entries(state ?? {})) {
    const destination = names.get(name) ?? name;
    if (destination === "$ticker" && Object.hasOwn(combinedState, "$ticker")) continue;
    if (dependencies.has(name) && !reused.has(name)) combinedState[destination] = value;
  }
  const result = canonicalCanvasSnapshot(researchCanvasSnapshot.parse({
    ...indexCanvasProgram(before, program),
    state: combinedState,
  }));
  assertPreviousBlocks(before, result);
  if (result.blocks.length <= before.blocks.length) throw new Error("블록을 추가할 수 없습니다.");
  return result;
}

import { describe, expect, it } from "vitest";
import { MAX_RESEARCH_CANVAS_PROGRAM_LENGTH, RESEARCH_CANVAS_BLOCK_LIMIT_MESSAGE } from "@/shared/lib/research-canvas-snapshot";
import { canvasStatements } from "./canvas-program";
import { processResearchCanvasDraft } from "./draft-validation";
import type { ResearchCanvas } from "./research-canvas";

const turn = { id: "next", question: "분기 근거를 추가해줘", answer: "반영했습니다.", status: "complete" };

function document(program: string) {
  return processResearchCanvasDraft({
    mode: "validate",
    document: { id: "edit-limits", title: "한계 검증", ticker: "NVDA", blocks: [], conversation: [], state: { $ticker: "NVDA" }, program },
  });
}

function stage(current: ResearchCanvas, ...edits: unknown[]) {
  return processResearchCanvasDraft({ mode: "stage", document: current, selectedIds: [], edits });
}

function rejectWithoutMutation(current: ResearchCanvas, operation: () => unknown, reason: RegExp | string) {
  const before = structuredClone(current);
  expect(operation).toThrow(reason);
  expect(current).toEqual(before);
}

function update(id: string, program: string, selectedIds = [id]) {
  return { kind: "update", patches: [{ type: "patch", selectedIds, program }] };
}

function create(program: string) {
  return { kind: "create", patches: [{ type: "patch", program }] };
}

function root(names: string[]) {
  return `root = Col([${names.join(", ")}])`;
}

function nestedPanels(names: string[]) {
  return names.map((name, index) => `${name} = Card([${names[index + 1] ?? 'Text("근거")'}])`);
}

const singlePanel = 'root = Col([annual])\nannual = Card([Title("연간")])';

describe("Research Canvas staged edit limits", () => {
  it("stages one existing panel plus 24 additions and commits the turn only once", () => {
    const current = document(singlePanel);
    const added = Array.from({ length: 24 }, (_, index) => `added_${index}`);
    const staged = stage(current, create([
      root(["annual", ...added]),
      ...added.map(name => `${name} = Card([Text("분기 근거")])`),
    ].join("\n")));
    expect(staged.blocks).toHaveLength(25);
    expect(staged.blocks[0]).toEqual(current.blocks[0]);
    expect(staged.conversation).toEqual([]);
    const result = processResearchCanvasDraft({ mode: "commit", document: staged, selectedIds: [], patches: [], turn });
    expect(result.blocks).toEqual(staged.blocks);
    expect(result.conversation).toHaveLength(1);
    rejectWithoutMutation(result, () => processResearchCanvasDraft({
      mode: "commit", document: result, selectedIds: [], patches: [], turn,
    }), /완료된 실행/);
  });

  it("updates the deepest of 100 nested blocks and rejects a named 101st block without changing it", () => {
    const names = Array.from({ length: 100 }, (_, index) => `depth_${index}`);
    const current = document([root(names.slice(0, 1)), ...nestedPanels(names)].join("\n"));
    const last = current.blocks.at(-1)!;
    expect(current.blocks).toHaveLength(100);
    const next = stage(current, update(last.id, 'depth_99 = Card([Title("가장 깊은 블록")])'));
    expect(next.blocks.map(block => block.id)).toEqual(current.blocks.map(block => block.id));
    expect(next.blocks.at(-1)).toMatchObject({ title: "가장 깊은 블록", parentId: current.blocks.at(-2)?.id });
    rejectWithoutMutation(next, () => stage(next, create([
      root(["depth_0", "overflow"]), 'overflow = Card([Text("상한 초과")])',
    ].join("\n"))), RESEARCH_CANVAS_BLOCK_LIMIT_MESSAGE);
    rejectWithoutMutation(next, () => stage(next, {
      kind: "move", blockId: next.blocks[0].id, targetId: last.id, position: "inside",
    }), /옮길 수 없습니다/);
  });

  it("retains inline content at the indexing limit instead of producing a 101st block", () => {
    const names = Array.from({ length: 100 }, (_, index) => `depth_${index}`);
    const current = document([root(names.slice(0, 1)), ...nestedPanels(names)].join("\n"));
    const last = current.blocks.at(-1)!;
    const next = stage(current, update(last.id, 'depth_99 = Card([Text("근거"), Table(["값"], [[10]])])'));
    expect(next.blocks.map(block => block.id)).toEqual(current.blocks.map(block => block.id));
    expect(canvasStatements(next.program!).get("depth_99")).toBe('Card([Text("근거"), Table(["값"], [[10]])])');
  });

  it("accepts a merged program at 256,000 characters and rejects one additional character atomically", () => {
    const current = document(singlePanel);
    const retained = 'root = Col([annual, added])\nannual = Card([Title("연간")])\n';
    const candidate = (length: number) => `added = Card([Text("${"a".repeat(length)}")])`;
    const padding = MAX_RESEARCH_CANVAS_PROGRAM_LENGTH - retained.length - candidate(0).length;
    const exact = stage(current, create(`root = Col([annual, added])\n${candidate(padding)}`));
    expect(exact.program).toHaveLength(MAX_RESEARCH_CANVAS_PROGRAM_LENGTH);
    const individuallyLegalPatch = `root = Col([annual, added])\n${candidate(padding + 1)}`;
    expect(individuallyLegalPatch.length).toBeLessThan(MAX_RESEARCH_CANVAS_PROGRAM_LENGTH);
    rejectWithoutMutation(current, () => stage(current, create(individuallyLegalPatch)), /256000/);
  });

  it("rejects a too-large inline reply without committing its otherwise valid edit", () => {
    const current = document(singlePanel);
    const prefix = "root = Col([reply])\n";
    const inline = (length: number) => `${prefix}reply = Card([Text("${"a".repeat(length)}")])`;
    const padding = MAX_RESEARCH_CANVAS_PROGRAM_LENGTH - inline(0).length;
    const patches = update(current.blocks[0].id, 'annual = Card([Title("연간 갱신")])').patches;
    const commit = (inlineChatProgram: string) => processResearchCanvasDraft({
      mode: "commit", document: current, selectedIds: [], patches, turn: { ...turn, inlineChatProgram },
    });
    expect(commit(inline(padding)).conversation.at(-1)?.inlineChatProgram).toHaveLength(MAX_RESEARCH_CANVAS_PROGRAM_LENGTH);
    rejectWithoutMutation(current, () => commit(inline(padding + 1)), /256000/);
  });

  it("preserves a shared Query and existing IDs when adding a nested data consumer", () => {
    const current = document([
      'root = Col([annual])',
      'annual = Card([Title("연간"), original])',
      'original = ResearchCanvasData("sec", filings)',
      'filings = Query("research_canvas_sec", {ticker:$ticker}, {rows:[]})',
      '$ticker = "NVDA"',
    ].join("\n"));
    const baseline = structuredClone(current);
    const [annual, original] = current.blocks;
    const next = stage(current, {
      ...create('root = Col([annual, quarterly])\nquarterly = Card([Title("분기"), ResearchCanvasData("sec", filings)])'),
      placement: { targetId: annual.id, position: "inside" },
    });
    expect(next.blocks).toHaveLength(4);
    expect(next.blocks[1]).toMatchObject({ id: original.id, declaration: original.declaration, parentId: annual.id });
    expect(next.blocks.find(block => block.declaration === "quarterly")?.parentId).toBe(annual.id);
    expect(next.program!.match(/\bQuery\(/g)).toHaveLength(1);
    expect(canvasStatements(next.program!).get("filings")).toBe(canvasStatements(current.program!).get("filings"));
    expect(next.state).toEqual(current.state);
    expect(current).toEqual(baseline);
  });

  it.each([
    ["unknown target", (id: string) => update(id, 'annual = Card([Text("수정")])', ["missing"]), /편집 대상 블록 전체/],
    ["duplicate target", (id: string) => update(id, 'annual = Card([Text("수정")])', [id, id]), /편집 대상과 수정 결과/],
    ["unauthorized declaration", (id: string) => update(id, 'annual = Card([Text("수정")])\nextra = Card([Text("추가")])'), /수정 대상으로 지정하지 않은/],
    ["malformed DSL", (id: string) => update(id, 'annual = Card([Text("수정"])'), /OpenUI|잘못된/],
    ["unresolved Query dependency", (id: string) => update(id, 'annual = Card([ResearchCanvasData("sec", missingQuery)])'), /OpenUI/],
    ["duplicate declaration", (id: string) => update(id, 'annual = Card([Text("첫째")])\nannual = Card([Text("둘째")])'), /중복되거나/],
    ["creation name collision", () => create('root = Col([annual, added])\nannual = Card([Text("덮어쓰기")])\nadded = Card([Text("추가")])'), /수정 대상으로 지정하지 않은/],
  ] as const)("rejects %s after an earlier valid staged edit", (_name, invalidEdit, reason) => {
    const current = document(singlePanel);
    const id = current.blocks[0].id;
    rejectWithoutMutation(current, () => stage(
      current, update(id, 'annual = Card([Title("먼저 수정")])'), invalidEdit(id),
    ), reason);
  });

  it.each(["create", "update"] as const)("rejects mixed create and update patches inside a single %s operation", kind => {
    const current = document(singlePanel);
    const append = create('root = Col([annual, quarterly])\nquarterly = Card([Title("분기")])').patches[0];
    const replace = update(current.blocks[0].id, 'annual = Card([Title("연간 갱신")])').patches[0];
    rejectWithoutMutation(current, () => stage(current, {
      kind, patches: kind === "create" ? [append, replace] : [replace, append],
    }), /추가·수정 작업과 편집 대상/);
  });

  it("rejects discarding an existing inline-derived child instead of reusing its ID for a replacement", () => {
    const current = document('root = Col([annual])\nannual = Card([Table(["연간"], [[2026]])])');
    const [annual, child] = current.blocks;
    expect(child.declaration).toMatch(/^_canvas_inline_/);
    rejectWithoutMutation(current, () => stage(current, update(
      annual.id, 'annual = Card([Table(["분기"], [[1]])])',
    )), /블록 배치 변경/);
  });
});

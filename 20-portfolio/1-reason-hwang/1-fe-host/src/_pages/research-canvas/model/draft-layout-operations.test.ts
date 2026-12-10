import { describe, expect, it } from "vitest";
import { canvasStatements, indexCanvasProgram } from "./canvas-program";
import { processResearchCanvasDraft } from "./draft-validation";
import { snapshotResearchCanvas, type ResearchCanvas } from "./research-canvas";

const program = [
  "root = Col([parent, destination, last])",
  'parent = Card([Title("분석"), first, second])',
  'first = Card([Title("첫째"), Text($label)])',
  'second = Card([Title("둘째"), Text($label)])',
  'destination = Col([Title("목적지")])',
  'last = Card([Title("마지막"), Text($label)])',
  '$label = "공용 변수"',
].join("\n");

function draft(): ResearchCanvas {
  const snapshot = indexCanvasProgram({ ticker: "", state: { $label: "저장값" }, blocks: [] }, program);
  return { ...snapshot, id: "draft", title: "분석", conversation: [] };
}

function commit(document: ResearchCanvas, selectedIds: string[], operation: unknown, patches: unknown[] = []) {
  const result = processResearchCanvasDraft({
    mode: "commit", document, selectedIds, operation, patches,
    turn: { id: "turn", status: "complete", question: "블록을 편집해줘", answer: "확인 중" },
  });
  return { result, answer: result.conversation.at(-1)?.answer };
}

describe("Research Canvas draft layout operations", () => {
  it("moves one sibling step and retains the selected ID, parent, and shared state", () => {
    const document = draft();
    const [parent, first, second, destination, last] = document.blocks;
    const { result, answer } = commit(document, [second.id], { kind: "move", blockId: second.id, direction: "up" });
    expect(result.blocks.map(block => block.id)).toEqual([parent.id, second.id, first.id, destination.id, last.id]);
    expect(result.blocks[1].parentId).toBe(parent.id);
    expect(result.state).toEqual(document.state);
    expect(answer).toBe("블록을 옮겼습니다.");
  });

  it("moves by the visible order after a layout-only drag", () => {
    const snapshot = indexCanvasProgram({ ticker: "", blocks: [] }, [
      "root = Col([a, b, c])",
      ...["a", "b", "c"].map(name => `${name} = Card([Title("${name}")])`),
    ].join("\n"));
    const [a, b, c] = snapshot.blocks;
    a.layout.y = 8;
    b.layout.y = 0;
    c.layout.y = 4;
    const document = { ...snapshot, id: "draft", title: "분석", conversation: [] };
    expect(commit(document, [], { kind: "move", blockId: a.id, direction: "up" }).result.blocks
      .map(block => block.id)).toEqual([b.id, a.id, c.id]);
    expect(commit(document, [], { kind: "move", blockId: a.id, direction: "down" }).result.blocks)
      .toEqual(snapshot.blocks);
  });

  it.each([
    { direction: "down" },
    { target: "pin", position: "after" },
    { target: "b", position: "after" },
  ])("keeps pinned slots through AI movement $direction $target", ({ direction, target, position }) => {
    const snapshot = indexCanvasProgram({ ticker: "", blocks: [] }, [
      "root = Col([a, pin, b])",
      ...["a", "pin", "b"].map(name => `${name} = Card([Title("${name}")])`),
    ].join("\n"));
    const [a, pin, b] = snapshot.blocks;
    pin.pinned = true;
    pin.layout = { x: 0, y: 4, w: 24, h: 4 };
    b.layout.y = 8;
    const document = { ...snapshot, id: "draft", title: "분석", conversation: [] };
    const destination = target === "pin" ? pin : b;
    const move = direction ? { direction } : { targetId: destination.id, position };
    const { result } = commit(document, [], { kind: "move", blockId: a.id, ...move });
    expect(result.blocks.map(block => block.id)).toEqual([b.id, pin.id, a.id]);
    expect(result.blocks[1]).toEqual(pin);
  });

  it("moves a selected block inside an unselected destination", () => {
    const document = draft();
    const [parent, first, second, destination, last] = document.blocks;
    const { result } = commit(document, [first.id], {
      kind: "move", blockId: first.id, targetId: destination.id, position: "inside",
    });
    expect(result.blocks.map(block => block.id)).toEqual([parent.id, second.id, destination.id, first.id, last.id]);
    expect(result.blocks[3].parentId).toBe(destination.id);
  });

  it("leaves a Card unchanged when a direct AI move targets its inside", () => {
    const document = draft();
    const [parent, , , , last] = document.blocks;
    const { result, answer } = commit(document, [], {
      kind: "move", blockId: last.id, targetId: parent.id, position: "inside",
    });
    expect(snapshotResearchCanvas(result)).toEqual(snapshotResearchCanvas(document));
    expect(answer).toBe("이 위치에서는 블록을 옮길 수 없습니다.");
  });

  it("deletes selected blocks and their descendants while preserving a shared binding", () => {
    const document = draft();
    const [parent, first, , destination, last] = document.blocks;
    const selectedIds = [parent.id, first.id, destination.id];
    const { result, answer } = commit(document, selectedIds, { kind: "delete", blockIds: selectedIds });
    expect(result.blocks).toEqual([last]);
    expect(result.program).toContain('$label = "공용 변수"');
    expect(result.state).toEqual(document.state);
    expect(answer).toBe("블록 3개를 삭제했습니다.");
    expect(document.blocks).toHaveLength(5);
  });

  it("keeps the snapshot for pinned sources, cycles, relative boundaries, and existing placement", () => {
    const document = draft();
    const [parent, first, second, destination] = document.blocks;
    second.pinned = true;
    const moves = [
      { blockId: second.id, direction: "up" },
      { blockId: parent.id, position: "inside", targetId: first.id },
      { blockId: first.id, direction: "up" },
      { blockId: parent.id, position: "before", targetId: destination.id },
    ];
    for (const move of moves) {
      const { result, answer } = commit(document, [move.blockId], { kind: "move", ...move });
      expect(snapshotResearchCanvas(result)).toEqual(snapshotResearchCanvas(document));
      expect(answer).not.toBe("블록을 옮겼습니다.");
    }
  });

  it("rejects unknown sources, forged destinations, and mixed operations and patches", () => {
    const document = draft();
    const [, first] = document.blocks;
    expect(() => commit(document, [first.id], { kind: "delete", blockIds: ["missing"] })).toThrow(/블록이 없거나/);
    expect(() => commit(document, [first.id], { kind: "move", blockId: first.id, position: "after", targetId: "missing" }))
      .toThrow(/블록이 없거나/);
    expect(() => commit(document, [first.id], { kind: "delete", blockIds: [first.id] }, [{ type: "patch", program }]))
      .toThrow(/한 번에 하나씩/);
  });
});

function stage(document: ResearchCanvas, selectedIds: string[], edits: unknown[]) {
  return processResearchCanvasDraft({ mode: "stage", document, selectedIds, edits });
}

function createBlocks(position: "before" | "after" | "inside", targetId: string) {
  return {
    kind: "create",
    placement: { position, targetId },
    patches: [{
      type: "patch",
      program: [
        "root = Col([parent, destination, last, addedFirst, addedSecond])",
        'addedFirst = Card([Title("추가 1")])',
        'addedSecond = Card([Title("추가 2")])',
      ].join("\n"),
    }],
  };
}

describe("Research Canvas staged edits", () => {
  it("rejects creating a block inside a Card", () => {
    const document = draft();
    expect(() => stage(document, [], [createBlocks("inside", document.blocks[0].id)]))
      .toThrow("이 블록은 다른 블록을 포함할 수 없습니다.");
    expect(document.program).toBe(program);
  });

  it("uses selected blocks as references while editing other blocks and creating nested content", () => {
    const document = draft();
    const [parent, first, second, destination] = document.blocks;
    const staged = stage(document, [first.id], [
      { kind: "update", patches: [{ type: "patch", selectedIds: [second.id],
        program: 'second = Card([Title("다른 근거"), Text("참고 내용을 반영")])' }] },
      createBlocks("inside", destination.id),
      { kind: "move", blockId: second.id, targetId: destination.id, position: "inside" },
    ]);
    expect(staged.blocks.find(block => block.id === second.id)).toMatchObject({ title: "다른 근거", parentId: destination.id });
    expect(staged.blocks.filter(block => block.parentId === destination.id).map(block => block.declaration))
      .toEqual(["addedFirst", "addedSecond", "second"]);
    expect(staged.blocks.find(block => block.id === first.id)).toMatchObject({ id: first.id, title: first.title, parentId: parent.id });
    expect(canvasStatements(staged.program!).get("first")).toBe(canvasStatements(document.program!).get("first"));
    expect(staged.blocks.find(block => block.id === parent.id)).toMatchObject({ id: parent.id, title: parent.title });
    const { result } = commit(staged, [first.id], { kind: "delete", blockIds: [second.id] });
    expect(result.blocks.some(block => block.id === second.id)).toBe(false);
    expect(canvasStatements(result.program!).get("first")).toBe(canvasStatements(document.program!).get("first"));
    expect(document.program).toBe(program);
  });

  it("commits independent target patches while keeping the original selected reference in the conversation", () => {
    const document = draft();
    const [, first, second, , last] = document.blocks;
    const selectedBlocks = [{ id: first.id, title: first.title }];
    const result = processResearchCanvasDraft({
      mode: "commit", document, selectedIds: [first.id],
      patches: [
        { type: "patch", selectedIds: [second.id], program: 'second = Card([Title("둘째 갱신"), Text($label)])' },
        { type: "patch", selectedIds: [last.id], program: 'last = Card([Title("마지막 갱신"), Text($label)])' },
      ],
      turn: { id: "reference-edit", status: "complete", question: "참고해 다른 블록을 고쳐줘", answer: "반영했습니다.", selectedBlocks },
    });
    expect(result.blocks.find(block => block.id === first.id)).toEqual(first);
    expect(result.blocks.find(block => block.id === second.id)?.title).toBe("둘째 갱신");
    expect(result.blocks.find(block => block.id === last.id)?.title).toBe("마지막 갱신");
    expect(result.conversation.at(-1)?.selectedBlocks).toEqual(selectedBlocks);
    expect(result.state).toEqual(document.state);
  });

  it("requires each patch to supply all of its explicitly declared edit targets", () => {
    const document = draft();
    const [, first, second] = document.blocks;
    expect(() => stage(document, [], [{ kind: "update", patches: [{ type: "patch", selectedIds: [first.id, second.id],
      program: 'first = Card([Title("갱신"), Text($label)])' }] }])).toThrow(/대상 블록 전체/);
    expect(() => stage(document, [], [{ kind: "delete", blockIds: [first.id, first.id] }])).toThrow(/중복/);
    expect(document.program).toBe(program);
  });

  it("applies an update, create and move in order and appends the turn only on commit", () => {
    const document = draft();
    const [parent, first, second, destination, last] = document.blocks;
    document.conversation = [{
      id: "previous", question: "이전 질문", answer: "이전 응답", status: "complete",
    }];
    const staged = stage(document, [first.id, second.id], [
      { kind: "update", patches: [{
        type: "patch", selectedIds: [first.id], program: 'first = Card([Title("갱신"), Text($label)])',
      }] },
      createBlocks("after", destination.id),
      { kind: "move", blockId: second.id, targetId: destination.id, position: "inside" },
    ]);
    expect(staged.blocks.map(block => block.declaration)).toEqual([
      "parent", "first", "destination", "second", "addedFirst", "addedSecond", "last",
    ]);
    expect(staged.blocks[1]).toMatchObject({ id: first.id, parentId: parent.id, title: "갱신" });
    expect(staged.blocks[3]).toMatchObject({ id: second.id, parentId: destination.id });
    expect(staged.blocks.at(-1)?.id).toBe(last.id);
    expect(staged.state).toEqual(document.state);
    expect(staged.conversation).toEqual(document.conversation);
    const { result } = commit(staged, [], undefined);
    expect(result.blocks).toEqual(staged.blocks);
    expect(result.conversation.map(turn => turn.id)).toEqual(["previous", "turn"]);
  });

  it("returns generated IDs for later edits and keeps new siblings in source order", () => {
    const document = draft();
    const [, , , destination, last] = document.blocks;
    const staged = stage(document, [], [createBlocks("inside", destination.id)]);
    const added = staged.blocks.filter(block => block.parentId === destination.id);
    expect(added.map(block => block.declaration)).toEqual(["addedFirst", "addedSecond"]);
    const [first, second] = added;
    const next = stage(staged, [first.id], [
      { kind: "move", blockId: first.id, targetId: last.id, position: "after" },
    ]);
    expect(next.blocks.at(-1)).toMatchObject({ id: first.id, declaration: "addedFirst" });
    expect(next.blocks.at(-1)?.parentId).toBeUndefined();
    expect(next.blocks.find(block => block.id === second.id)?.parentId).toBe(destination.id);
  });

  it("rejects a later pinned or unknown edit without changing the baseline", () => {
    const document = draft();
    const [, first, , destination] = document.blocks;
    first.pinned = true;
    const baseline = structuredClone(document);
    const create = createBlocks("before", destination.id);
    expect(() => stage(document, [first.id], [
      create, { kind: "move", blockId: first.id, direction: "down" },
    ])).toThrow(/고정된 블록/);
    expect(() => stage(document, [first.id], [
      create, { kind: "delete", blockIds: ["missing"] },
    ])).toThrow(/블록이 없거나/);
    expect(document).toEqual(baseline);
  });

  it("rejects no-op moves, unknown placement anchors and create patches that update selected blocks", () => {
    const document = draft();
    const [parent, first, , destination] = document.blocks;
    expect(() => stage(document, [parent.id], [
      { kind: "move", blockId: parent.id, targetId: destination.id, position: "before" },
    ])).toThrow(/옮길 수 없습니다/);
    expect(() => stage(document, [first.id], [
      { kind: "update", patches: [{
        type: "patch", selectedIds: [first.id], program: 'first = Card([Title("첫째"), Text($label)])',
      }] },
    ])).toThrow(/변경 사항/);
    expect(() => stage(document, [], [createBlocks("after", "missing")])).toThrow(/배치 위치/);
    expect(() => stage(document, [first.id], [
      { kind: "create", patches: [{
        type: "patch", selectedIds: [first.id], program: 'first = Card([Title("갱신"), Text($label)])',
      }] },
    ])).toThrow(/편집 대상/);
  });
});

describe("Research Canvas rich-text patches", () => {
  const document = { type: "doc", content: [{ type: "paragraph", content: [{ type: "text", text: "변경" }] }] };
  const editor = 'memo = RichTextEditor($memo, "메모")';
  const patch = { type: "patch", program: editor, state: { $memo: document } };

  function stageRichText(sibling: string, state: Record<string, unknown> = patch.state) {
    const snapshot = indexCanvasProgram({ ticker: "", blocks: [], state: { $keep: "저장값" } }, [
      "root = Col([memo, sibling])",
      '$memo = {type: "doc", content: [{type: "paragraph"}]}',
      '$keep = "초기값"',
      editor,
      sibling,
    ].join("\n"));
    const selectedIds = [snapshot.blocks[0].id];
    return processResearchCanvasDraft({
      mode: "stage",
      document: { ...snapshot, id: "draft", title: "분석", conversation: [] },
      selectedIds,
      edits: [{ kind: "update", patches: [{ ...patch, selectedIds, state }] }],
    });
  }

  it("accepts a state-only edit to the dedicated binding and preserves unrelated state", () => {
    const result = stageRichText('sibling = Card([Text($keep)])');
    expect(result.state).toEqual({ $keep: "저장값", $memo: document });
  });

  it("rejects a document change when a different block also reads the binding", () => {
    expect(() => stageRichText('sibling = RichTextEditor($memo, "같은 데이터")')).toThrow("전용으로 연결");
  });

  it("rejects changes targeting unrelated bindings", () => {
    expect(() => stageRichText('sibling = Card([Text($keep)])', { $keep: document })).toThrow("전용으로 연결");
  });
});

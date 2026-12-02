import { describe, expect, it } from "vitest";
import { indexCanvasProgram } from "./canvas-program";
import { processResearchCanvasDraft } from "./draft-validation";
import { snapshotResearchCanvas, type ResearchCanvas } from "./research-canvas";

const program = [
  "root = Col([parent, destination, last])",
  'parent = Card([Title("분석"), first, second])',
  'first = Disclosure("첫째", [Text($label)])',
  'second = Disclosure("둘째", [Text($label)])',
  'destination = Card([Title("목적지")])',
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
    expect(answer).toBe("선택한 블록을 옮겼습니다.");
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

  it("deletes selected blocks and their descendants while preserving a shared binding", () => {
    const document = draft();
    const [parent, first, , destination, last] = document.blocks;
    const selectedIds = [parent.id, first.id, destination.id];
    const { result, answer } = commit(document, selectedIds, { kind: "delete", blockIds: selectedIds });
    expect(result.blocks).toEqual([last]);
    expect(result.program).toContain('$label = "공용 변수"');
    expect(result.state).toEqual(document.state);
    expect(answer).toBe("선택한 블록 3개를 삭제했습니다.");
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
      expect(answer).not.toBe("선택한 블록을 옮겼습니다.");
    }
  });

  it("rejects out-of-scope sources, forged destinations, and mixed operations and patches", () => {
    const document = draft();
    const [parent, first] = document.blocks;
    expect(() => commit(document, [first.id], { kind: "delete", blockIds: [parent.id] })).toThrow(/선택 범위/);
    expect(() => commit(document, [first.id], { kind: "move", blockId: first.id, position: "after", targetId: "missing" }))
      .toThrow(/선택 범위/);
    expect(() => commit(document, [first.id], { kind: "delete", blockIds: [first.id] }, [{ type: "patch", program }]))
      .toThrow(/한 번에 하나씩/);
  });
});

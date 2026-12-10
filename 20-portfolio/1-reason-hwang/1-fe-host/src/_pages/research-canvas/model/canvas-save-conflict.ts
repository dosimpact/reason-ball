import { richTextDocumentSchema, type RichTextDocument } from "@/shared/lib/rich-text-document";
import { canvasStatements, reachableCanvasReferences } from "./canvas-program";
import type { ResearchCanvas } from "./research-canvas";

export type CanvasConflict = {
  localTitles: string[];
  serverTitles: string[];
  localEdit: string;
};

export function canvasValueKey(value: unknown) {
  return JSON.stringify(value, (_name, item: unknown) => {
    if (!item || typeof item !== "object" || Array.isArray(item)) return item;
    return Object.fromEntries(Object.entries(item).sort(([left], [right]) => left.localeCompare(right)));
  });
}

function changedCanvasBlockTitles(base: ResearchCanvas, next: ResearchCanvas) {
  const previousBlocks = new Map(base.blocks.map(block => [block.id, block]));
  const nextBlocks = new Map(next.blocks.map(block => [block.id, block]));
  const previousOrder = new Map(base.blocks.filter(block => nextBlocks.has(block.id)).map((block, index) => [block.id, index]));
  const nextOrder = new Map(next.blocks.filter(block => previousBlocks.has(block.id)).map((block, index) => [block.id, index]));
  const oldStatements = canvasStatements(base.program ?? "");
  const newStatements = canvasStatements(next.program ?? "");
  const titles = new Set(base.blocks.filter(block => !nextBlocks.has(block.id)).map(block => block.title));
  for (const block of next.blocks) {
    const previous = previousBlocks.get(block.id);
    if (canvasValueKey(previous) !== canvasValueKey(block) || previousOrder.get(block.id) !== nextOrder.get(block.id)) {
      titles.add(block.title);
      continue;
    }
    if (!block.declaration) continue;
    const references = reachableCanvasReferences(newStatements, block.declaration);
    if ([...references].some(name => oldStatements.get(name) !== newStatements.get(name)
      || canvasValueKey(base.state?.[name]) !== canvasValueKey(next.state?.[name]))) titles.add(block.title);
  }
  return [...titles];
}

function richTextPlainText(document: RichTextDocument): string {
  return (document.content ?? []).map(block => {
    if (block.type !== "table") return block.content?.map(node => node.text).join("") ?? "";
    return block.content.map(row => row.content.map(cell =>
      cell.content.map(paragraph => paragraph.content?.map(node => node.text).join("") ?? "").join(" "),
    ).join("\t")).join("\n");
  }).join("\n");
}

export function describeCanvasSaveConflict(
  base: ResearchCanvas, edited: ResearchCanvas, changes: object, server?: ResearchCanvas,
): CanvasConflict {
  const localTitles = changedCanvasBlockTitles(base, edited);
  const statements = canvasStatements(edited.program ?? "");
  const memoText = Object.entries(edited.state ?? {}).flatMap(([name, value]) => {
    if (canvasValueKey(base.state?.[name]) === canvasValueKey(value)) return [];
    const document = richTextDocumentSchema.safeParse(value).data;
    if (!document) return [];
    const titles = edited.blocks.filter(block =>
      block.declaration && reachableCanvasReferences(statements, block.declaration).has(name),
    ).map(block => block.title);
    return [`${titles.join(", ") || name}\n${richTextPlainText(document)}`];
  });
  const json = JSON.stringify(changes, null, 2);
  return {
    localTitles,
    serverTitles: server ? changedCanvasBlockTitles(base, server) : [],
    localEdit: memoText.length ? [...memoText, `편집 데이터 (JSON)\n${json}`].join("\n\n") : json,
  };
}

import type { RichTextDocument } from "@/shared/lib/rich-text-document";
import { inlineTokens } from "./markdown";

type Block = NonNullable<RichTextDocument["content"]>[number];
type Paragraph = Extract<Block, { type: "paragraph" }>;
type Table = Extract<Block, { type: "table" }>;
type TextNode = NonNullable<Paragraph["content"]>[number];
type Mark = NonNullable<TextNode["marks"]>[number];

function markdownText(text: string, marks: Mark[] = []): TextNode[] {
  const nodes: TextNode[] = [];
  for (const token of inlineTokens(text)) {
    if (token.kind === "text" || token.kind === "code") {
      nodes.push({ type: "text", text: token.text, ...(marks.length ? { marks } : {}) });
    } else if (token.kind === "bold" || token.kind === "italic") {
      nodes.push(...markdownText(token.text, [...marks, { type: token.kind }]));
    } else if (token.kind === "link" && token.href) {
      nodes.push(...markdownText(token.text, [...marks, { type: "link", attrs: { href: token.href } }]));
    } else {
      nodes.push(...markdownText(token.text, marks));
    }
  }
  return nodes;
}

export function richTextFromMarkdown(source: string): RichTextDocument {
  const content: Block[] = [];
  let fenced = false;
  for (const line of source.split(/\r\n?|\n/)) {
    if (line.trimStart().startsWith("```")) {
      fenced = !fenced;
      continue;
    }
    if (!line.trim()) continue;
    if (fenced) {
      content.push({ type: "paragraph", content: [{ type: "text", text: line }] });
      continue;
    }
    const heading = /^(#{1,3})[ \t]+(.+)$/.exec(line);
    if (heading) {
      const level = heading[1] === "#" ? 1 : heading[1] === "##" ? 2 : 3;
      content.push({ type: "heading", attrs: { level }, content: markdownText(heading[2]) });
    } else {
      content.push({ type: "paragraph", content: markdownText(line) });
    }
  }
  return normalizeRichTextTables({ type: "doc", content });
}

function tableCells(block: Block | undefined, requireOuterPipes = false) {
  if (block?.type !== "paragraph") return null;
  const runs = block.content ?? [];
  const line = runs.map(run => run.text).join("");
  if (!line.includes("|")) return null;
  const trimmed = line.trim();
  const outerPipes = trimmed.startsWith("|") && trimmed.endsWith("|");
  if (requireOuterPipes && !outerPipes) return null;
  const start = line.indexOf(trimmed) + Number(trimmed.startsWith("|"));
  const end = line.indexOf(trimmed) + trimmed.length - Number(trimmed.endsWith("|"));
  let cursor = start;
  const cells = line.slice(start, end).split("|").map(cell => {
    const left = cursor + cell.length - cell.trimStart().length;
    const right = cursor + cell.trimEnd().length;
    cursor += cell.length + 1;
    const parts: TextNode[] = [];
    let offset = 0;
    for (const run of runs) {
      const fragment = run.text.slice(Math.max(0, left - offset), Math.max(0, right - offset));
      if (fragment) parts.push({ ...run, text: fragment });
      offset += run.text.length;
    }
    return parts;
  });
  return { cells, outerPipes };
}

function tableRow(cells: TextNode[][], cellType: "tableHeader" | "tableCell"): Table["content"][number] {
  return {
    type: "tableRow",
    content: cells.map(content => ({
      type: cellType,
      content: [{ type: "paragraph", ...(content.length ? { content } : {}) }],
    })),
  };
}

/** Upgrade only complete pipe-table sequences in existing paragraph-based documents. */
export function normalizeRichTextTables(document: RichTextDocument): RichTextDocument {
  const blocks = document.content ?? [];
  const content: Block[] = [];
  let index = 0;
  while (index < blocks.length) {
    const header = tableCells(blocks[index]);
    const divider = header && tableCells(blocks[index + 1]);
    if (!header || !divider || divider.cells.length !== header.cells.length
      || !divider.cells.every(cell => /^:?-{3,}:?$/.test(cell.map(run => run.text).join("")))) {
      content.push(blocks[index++]);
      continue;
    }
    const rows = [tableRow(header.cells, "tableHeader")];
    index += 2;
    let row = tableCells(blocks[index], header.outerPipes);
    while (row?.cells.length === header.cells.length) {
      rows.push(tableRow(row.cells, "tableCell"));
      row = tableCells(blocks[++index], header.outerPipes);
    }
    content.push({ type: "table", content: rows });
  }
  return { type: "doc", content };
}

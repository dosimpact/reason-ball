import { Fragment, type ReactNode } from "react";
import { documentLinkUrl } from "@/shared/lib/web-url";

// A small Markdown renderer that builds React elements and never injects HTML.
// Inline: **bold**, *italic*, ~~strike~~, `code`, [text](https://...).
// Blocks: paragraphs, # headings, - and 1. lists, > quotes, ``` code, ---, | tables |.

const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+?\*\*|__[^_\n]+?__)|(~~[^~\n]+?~~)|(\*[^*\s][^*\n]*?\*|_[^_\s][^_\n]*?_)|(\[[^\]\n]+\]\([^)\s]+\))/;

type InlineToken = { kind: "text" | "code" | "bold" | "strike" | "italic"; text: string }
  | { kind: "link"; text: string; href: string | null };

export function* inlineTokens(text: string): Generator<InlineToken> {
  let rest = text;
  while (rest) {
    const m = INLINE.exec(rest);
    if (!m) {
      yield { kind: "text", text: rest };
      break;
    }
    if (m.index) yield { kind: "text", text: rest.slice(0, m.index) };
    const token = m[0];
    if (m[1]) yield { kind: "code", text: token.slice(1, -1) };
    else if (m[2]) yield { kind: "bold", text: token.slice(2, -2) };
    else if (m[3]) yield { kind: "strike", text: token.slice(2, -2) };
    else if (m[4]) yield { kind: "italic", text: token.slice(1, -1) };
    else {
      const close = token.indexOf("](");
      yield { kind: "link", text: token.slice(1, close), href: documentLinkUrl(token.slice(close + 2, -1)) };
    }
    rest = rest.slice(m.index + token.length);
  }
}

export function inline(text: string, key = "i"): ReactNode {
  const out = Array.from(inlineTokens(text), (token, index) => {
    const k = `${key}-${index}`;
    switch (token.kind) {
      case "text": return token.text;
      case "code": return <code key={k} className="iui-code">{token.text}</code>;
      case "bold": return <strong key={k}>{inline(token.text, k)}</strong>;
      case "strike": return <s key={k}>{inline(token.text, k)}</s>;
      case "italic": return <em key={k}>{inline(token.text, k)}</em>;
      case "link":
        return token.href
          ? <a key={k} className="iui-link" href={token.href} target="_blank" rel="noopener noreferrer">{inline(token.text, k)}</a>
          : <Fragment key={k}>{inline(token.text, k)}</Fragment>;
    }
  });
  return out.length === 1 ? out[0] : out;
}

type ListBlock = {
  kind: "list";
  ordered: boolean;
  start: number;
  items: { text: string; children: ListBlock[] }[];
};

type Block =
  | { kind: "p" | "quote"; text: string }
  | { kind: "h"; level: number; text: string }
  | ListBlock
  | { kind: "code"; text: string }
  | { kind: "hr" }
  | { kind: "table"; head: string[]; rows: string[][] };

const LIST_ITEM = /^([ \t]*)(?:[-*+]|(\d+)[.)])[ \t]+(.*)$/;
const HORIZONTAL_RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;
const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

function listMarker(line: string) {
  const match = LIST_ITEM.exec(line);
  if (!match || HORIZONTAL_RULE.test(line)) return;
  const [, spacing, ordinal, text] = match;
  return { indent: indentWidth(spacing), ordinal, text };
}

function indentWidth(spacing: string) {
  return spacing.replaceAll("\t", "    ").length;
}

function rootListMarker(line: string) {
  const marker = listMarker(line);
  return marker && marker.indent <= 3 ? marker : undefined;
}

function parseList(lines: string[], index: number, first: NonNullable<ReturnType<typeof listMarker>>): { block: ListBlock; next: number } {
  const items: ListBlock["items"] = [{ text: first.text, children: [] }];
  const ordered = first.ordinal !== undefined;
  let next = index + 1;
  while (next < lines.length) {
    let current = next;
    while (current < lines.length && !lines[current].trim()) current++;
    if (current === lines.length) break;
    const line = lines[current];
    const marker = listMarker(line);
    const last = items[items.length - 1];
    if (marker && marker.indent > first.indent) {
      const nested = parseList(lines, current, marker);
      last.children.push(nested.block);
      next = nested.next;
    } else if (marker && marker.indent === first.indent && (marker.ordinal !== undefined) === ordered) {
      items.push({ text: marker.text, children: [] });
      next = current + 1;
    } else if (!marker && current === next && indentWidth(/^[ \t]*/.exec(line)![0]) >= first.indent + 2
      && !HORIZONTAL_RULE.test(line) && !last.children.length) {
      last.text += ` ${line.trim()}`;
      next++;
    } else {
      break;
    }
  }
  const block: ListBlock = { kind: "list", ordered, start: Number(first.ordinal ?? 1), items };
  return { block, next };
}

function blocks(source: string): Block[] {
  const lines = source.replace(/\r\n?/g, "\n").split("\n");
  const out: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }
    if (/^\s*```/.test(line)) {
      const body: string[] = [];
      for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) body.push(lines[i]);
      out.push({ kind: "code", text: body.join("\n") });
      i++;
      continue;
    }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (heading) {
      out.push({ kind: "h", level: heading[1].length, text: heading[2] });
      i++;
      continue;
    }
    if (HORIZONTAL_RULE.test(line)) {
      out.push({ kind: "hr" });
      i++;
      continue;
    }
    if (line.includes("|") && i + 1 < lines.length && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(lines[i + 1])) {
      const head = cells(line);
      const rows: string[][] = [];
      for (i += 2; i < lines.length && lines[i].includes("|") && lines[i].trim(); i++) rows.push(cells(lines[i]));
      out.push({ kind: "table", head, rows });
      continue;
    }
    if (/^\s*>/.test(line)) {
      const body: string[] = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) body.push(lines[i].replace(/^\s*>\s?/, ""));
      out.push({ kind: "quote", text: body.join(" ") });
      continue;
    }
    const item = rootListMarker(line);
    if (item) {
      const list = parseList(lines, i, item);
      out.push(list.block);
      i = list.next;
      continue;
    }
    const body: string[] = [];
    for (; i < lines.length && lines[i].trim() && !rootListMarker(lines[i])
      && !HORIZONTAL_RULE.test(lines[i]) && !/^(#{1,4})\s|^\s*```|^\s*>/.test(lines[i]); i++) body.push(lines[i].trim());
    out.push({ kind: "p", text: body.join(" ") });
  }
  return out;
}

function MarkdownList({ block }: { block: ListBlock }) {
  const Tag = block.ordered ? "ol" : "ul";
  return (
    <Tag start={block.ordered ? block.start : undefined}>
      {block.items.map(({ text, children }, index) => (
        <li key={index}>
          {inline(text)}
          {children.map((child, childIndex) => <MarkdownList key={childIndex} block={child} />)}
        </li>
      ))}
    </Tag>
  );
}

export function MarkdownBlocks({ text }: { text: string }) {
  return (
    <>
      {blocks(text).map((b, i) => {
        const k = `b${i}`;
        switch (b.kind) {
          case "p":
            return <p key={k}>{inline(b.text, k)}</p>;
          case "quote":
            return <blockquote key={k}>{inline(b.text, k)}</blockquote>;
          case "h":
            return (
              <div key={k} role="heading" aria-level={b.level + 1} className={`iui-md-h iui-md-h${b.level}`}>
                {inline(b.text, k)}
              </div>
            );
          case "code":
            return (
              <pre key={k} className="iui-code-block">
                <code>{b.text}</code>
              </pre>
            );
          case "hr":
            return <hr key={k} className="iui-divider" />;
          case "list":
            return <MarkdownList key={k} block={b} />;
          case "table":
            return (
              <div key={k} className="iui-table-scroll">
                <table className="iui-table">
                  <thead>
                    <tr>{b.head.map((h, j) => <th key={j}>{inline(h, `${k}-h${j}`)}</th>)}</tr>
                  </thead>
                  <tbody>
                    {b.rows.map((r, j) => (
                      <tr key={j}>{r.map((c, m) => <td key={m}>{inline(c, `${k}-${j}-${m}`)}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
        }
      })}
    </>
  );
}

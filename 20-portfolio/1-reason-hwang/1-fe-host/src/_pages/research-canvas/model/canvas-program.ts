import { mergeStatements, parseExpression, tokenize, walkAST } from "@openuidev/lang-core";
import { researchCanvasBlockComponents, researchCanvasChildSlots, researchCanvasDropContainers } from "@/shared/lib/research-canvas-components";
import { canvasCommonTicker, normalizeCanvasTicker, MAX_RESEARCH_CANVAS_BLOCKS, MAX_RESEARCH_CANVAS_LAYOUT_Y, MAX_RESEARCH_CANVAS_PROGRAM_LENGTH, RESEARCH_CANVAS_BLOCK_LIMIT_MESSAGE } from "@/shared/lib/research-canvas-snapshot";
import { orderedCanvasGridIds, packCanvasGrid, reorderCanvasGrid } from "./canvas-grid";
import type { Block, Snapshot } from "./research-canvas";

export type CanvasDropPosition = "before" | "after" | "inside" | "left" | "right" | "above" | "below";
const identifier = /^[A-Za-z_][A-Za-z_0-9]*$/;
const componentTitles: Record<string, string> = {
  Card: "분석 카드", Col: "분석 그룹", Row: "가로 그룹", Box: "분석 상자", Grid: "그리드",
  FinancialChart: "가격 차트", FinancialChartPlot: "가격 차트", ResearchCanvasRsi: "RSI",
  FinancialSeriesChart: "시계열 차트", Table: "표", ResearchCanvasData: "데이터",
  Chart: "차트", RadarChart: "레이더 차트", WaterfallChart: "워터폴 차트",
  SankeyDiagram: "흐름도", FlowGraph: "관계 흐름도", Heatmap: "히트맵", Treemap: "트리맵", RichTextEditor: "문서 편집",
};
export function splitSource(source: string, separators: string): string[] {
  const pieces: string[] = [];
  let start = 0;
  let depth = 0;
  let quote = "";
  for (let index = 0; index < source.length; index++) {
    const char = source[index];
    if (quote) {
      if (char === "\\") index++;
      else if (char === quote) quote = "";
    } else if (char === '"' || char === "'") quote = char;
    else if ("([{".includes(char)) depth++;
    else if (")]}".includes(char)) depth--;
    else if (!depth && separators.includes(char)) {
      pieces.push(source.slice(start, index).trim());
      start = index + 1;
    }
  }
  pieces.push(source.slice(start).trim());
  return pieces.filter(Boolean);
}

function stripCanvasComments(program: string): string {
  // Match quoted text first so URLs and comment markers inside strings remain intact.
  return program.replace(/"(?:[^"\\]|\\[\s\S])*(?:"|\\?$)|'(?:[^'\\]|\\[\s\S])*(?:'|\\?$)|(?:\/\/|#)[^\r\n]*/g,
    part => part.startsWith('"') || part.startsWith("'") ? part : "");
}

export function canvasStatements(program: string): Map<string, string> {
  const sourceWithoutComments = stripCanvasComments(program.trim().replace(/^```[^\n]*\n|\n```$/g, ""));
  return new Map(splitSource(sourceWithoutComments, ";\n").flatMap(source => {
    const match = /^(\$?[A-Za-z_]\w*)\s*=\s*([\s\S]+)$/.exec(source);
    return match ? [[match[1], match[2]]] : [];
  }));
}

export function declarationReferences(value: string): string[] {
  const refs = new Set<string>();
  walkAST(parseExpression(tokenize(value)), node => {
    if (node.k === "Ref" || node.k === "RuntimeRef" || node.k === "StateRef") refs.add(node.n);
    if (node.k === "Assign") refs.add(node.target);
  });
  return [...refs];
}

const sourceToken = /"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\$?[A-Za-z_]\w*/g;

export function rewriteCanvasReferences(value: string, names: Map<string, string>): string {
  return value.replace(sourceToken, (token, index: number) => {
    if (!names.has(token) || token.startsWith('"') || token.startsWith("'")) return token;
    const before = value.slice(0, index);
    const after = value.slice(index + token.length);
    if (!token.startsWith("$") && (/^\s*\(/.test(after) || /[.@]\s*$/.test(before)
      || (/^[\t ]*:/.test(after) && /[,{]\s*$/.test(before)))) return token;
    return names.get(token)!;
  });
}

const serialize = (statements: Map<string, string>) => [...statements].map(([name, value]) => `${name} = ${value}`).join("\n");

function componentCall(value: string) {
  const match = /^([A-Z]\w*)\s*\(([\s\S]*)\)$/.exec(value);
  return match ? { name: match[1], args: splitSource(match[2], ",") } : undefined;
}

export function richTextEditorBinding(expression: string) {
  const call = componentCall(expression);
  if (call?.name !== "RichTextEditor") return undefined;
  const binding = call.args[0];
  return /^\$[A-Za-z_]\w*$/.test(binding ?? "") ? binding : undefined;
}

export function childSlots(value: string) {
  const call = componentCall(value);
  if (!call) return [];
  const indices = researchCanvasChildSlots[call.name] ?? [];
  return indices.flatMap(index => {
    const list = call.args[index];
    return list?.startsWith("[") && list.endsWith("]")
      ? [{ index, items: splitSource(list.slice(1, -1), ",") }]
      : [];
  });
}

function replaceSlot(value: string, index: number, items: string[]) {
  const call = componentCall(value);
  if (!call || !childSlots(value).some(slot => slot.index === index)) throw new Error("이 위치에는 블록을 추가할 수 없습니다.");
  call.args[index] = `[${items.join(", ")}]`;
  return `${call.name}(${call.args.join(", ")})`;
}

/** Give inline editable children stable declarations before indexing or saving them. */
export function normalizeCanvasProgram(program: string): string {
  const statements = canvasStatements(program);
  let available = MAX_RESEARCH_CANVAS_BLOCKS - locations(statements).length;
  const visited = new Set<string>();
  let sequence = 0;
  let changed = false;
  function walk(owner: string) {
    if (visited.has(owner)) return;
    visited.add(owner);
    let expression = statements.get(owner) ?? "";
    for (const slot of childSlots(expression)) {
      const items = slot.items.map(item => {
        if (identifier.test(item)) { walk(item); return item; }
        if (!available || !researchCanvasBlockComponents.has(componentCall(item)?.name ?? "")) return item;
        let name: string;
        do { name = `_canvas_inline_${++sequence}`; } while (statements.has(name));
        statements.set(name, item);
        available--;
        changed = true;
        walk(name);
        return name;
      });
      expression = replaceSlot(expression, slot.index, items);
    }
    if (statements.has(owner)) statements.set(owner, expression);
  }
  walk("root");
  // Existing full canvases remain readable; their unindexed inline content still renders.
  const normalized = changed || stripCanvasComments(program) !== program ? serialize(statements) : program;
  if (normalized.length > MAX_RESEARCH_CANVAS_PROGRAM_LENGTH) return program;
  try { locations(statements); }
  catch { return program; } // An inline ancestor may expose shared or excess named boundaries.
  return normalized;
}

type Location = { declaration: string; parent?: string; owner: string; slot: number; component: string; run: number; runLength: number; runIndex: number };

function canvasRunKey({ owner, slot, run }: Location): string {
  return `${owner}:${slot}:${run}`;
}

function locations(statements: Map<string, string>) {
  const seen = new Set<string>(["root"]);
  const result: Location[] = [];
  function walk(owner: string, parent?: string) {
    for (const { index, items } of childSlots(statements.get(owner) ?? "")) {
      let run = -1;
      let runIndex = 0;
      const editable = items.map(name => identifier.test(name) && researchCanvasBlockComponents.has(componentCall(statements.get(name) ?? "")?.name ?? ""));
      for (const [position, name] of items.entries()) {
        if (editable[position]) {
          if (!editable[position - 1]) { run++; runIndex = 0; }
          else runIndex++;
        }
        if (!identifier.test(name)) continue;
        const component = componentCall(statements.get(name) ?? "")?.name;
        if (!component) continue;
        const boundary = researchCanvasBlockComponents.has(component);
        if (!boundary && !childSlots(statements.get(name) ?? "").length) continue;
        if (seen.has(name)) throw new Error("편집할 선언은 캔버스에서 한 번만 참조할 수 있습니다.");
        seen.add(name);
        if (boundary) {
          if (result.length === MAX_RESEARCH_CANVAS_BLOCKS) throw new Error(RESEARCH_CANVAS_BLOCK_LIMIT_MESSAGE);
          let runLength = runIndex + 1;
          while (editable[position + runLength - runIndex]) runLength++;
          result.push({ declaration: name, parent, owner, slot: index, component, run, runLength, runIndex });
        }
        walk(name, boundary ? name : parent);
      }
    }
  }
  walk("root");
  return result;
}

export function validateCanvasObjectKeys(expressions: Iterable<string>): void {
  for (const expression of expressions) {
    if (!expression.includes("{")) continue;
    // The SDK recovers an unreadable key as "?". Rename explicit "?" string
    // tokens in this validation-only parse so valid literal keys remain allowed.
    const tokens = tokenize(expression).map(token => token.v === "?" ? { ...token, v: "quotedQuestionMark" } : token);
    walkAST(parseExpression(tokens), node => {
      if (node.k === "Obj" && node.entries.some(([key]) => key === "?")) {
        throw new Error('Invalid OpenUI object key. Quote object keys that contain non-ASCII characters, e.g. {"주가": 60}.');
      }
    });
  }
}

export function validateCanvasBlockStructure(program: string): void {
  const declarations = canvasStatements(program);
  validateCanvasObjectKeys(declarations.values());
  locations(declarations);
}

export function reachableCanvasReferences(statements: Map<string, string>, declaration = "root"): Set<string> {
  const used = new Set<string>();
  const pending = [declaration];
  while (pending.length) {
    const name = pending.pop()!;
    if (used.has(name)) continue;
    used.add(name);
    const expression = statements.get(name);
    if (expression) pending.push(...declarationReferences(expression));
  }
  return used;
}

export function pruneCanvasProgram(program: string): string {
  const statements = canvasStatements(program);
  const used = reachableCanvasReferences(statements);
  return serialize(new Map([...statements].filter(([name]) => used.has(name))));
}

function programForDeclaration(statements: Map<string, string>, declaration: string): string {
  const used = reachableCanvasReferences(statements, declaration);
  const selected = new Map([...statements].filter(([name]) => used.has(name)));
  selected.set("root", `Col([${declaration}])`);
  return serialize(selected);
}

function heading(expression: string, component: string): string | undefined {
  const call = componentCall(expression);
  if (component === "CanvasItem" || component === "RichTextEditor") {
    const title = call?.args[1];
    const ast = parseExpression(tokenize(title ?? ""));
    if (ast.k === "Str") return ast.v;
  }
  const match = /\bTitle\s*\(\s*("(?:\\.|[^"\\])*")/.exec(expression);
  if (match) {
    const ast = parseExpression(tokenize(match[1]));
    if (ast.k === "Str") return ast.v;
  }
}

export function canvasBlockPresentation(snapshot: Snapshot) {
  const statements = canvasStatements(snapshot.program ?? "");
  const byId = new Map(snapshot.blocks.map(block => [block.id, block]));

  return new Map(snapshot.blocks.map(block => {
    const ancestors: Block[] = [];
    const visited = new Set([block.id]);
    let parent = block.parentId ? byId.get(block.parentId) : undefined;
    while (parent && !visited.has(parent.id)) {
      ancestors.push(parent);
      visited.add(parent.id);
      parent = parent.parentId ? byId.get(parent.parentId) : undefined;
    }

    const expression = statements.get(block.declaration ?? "") ?? "";
    const component = componentCall(expression)?.name ?? "";
    const titleItem = childSlots(expression).flatMap(slot => slot.items)
      .map(item => statements.get(item) ?? item).find(item => componentCall(item)?.name === "Title");
    const ownTitle = component === "RichTextEditor" || titleItem !== undefined;
    const repeatedTitle = ancestors.some(ancestor => ancestor.title === block.title);
    const defaultTitle = componentTitles[component] ?? component;
    const compact = ownTitle || repeatedTitle || (ancestors.length > 0 && block.title === defaultTitle);
    const label = repeatedTitle ? `${block.title} · ${defaultTitle || block.declaration}` : block.title;
    const displayTitle = (titleItem && heading(titleItem, "Title")) || heading(expression, component) || block.title;
    return [block.id, { ancestors, compact, label, displayTitle, card: component === "Card" }] as const;
  }));
}

export function indexCanvasProgram(snapshot: Snapshot, program: string, metadata?: Map<string, Partial<Block>>): Snapshot {
  const statements = canvasStatements(normalizeCanvasProgram(program));
  const before = canvasStatements(snapshot.program ?? "");
  const prior = new Map(snapshot.blocks.map(block => [block.declaration, block]));
  const entries = locations(statements);
  const savedTails = new Map<string, { lastIndex: number; layout: Block["layout"] }>();
  for (const entry of entries) {
    const layout = prior.get(entry.declaration)?.layout;
    if (!layout) continue;
    const key = canvasRunKey(entry);
    const tail = savedTails.get(key);
    const isLater = !tail || layout.y > tail.layout.y || (layout.y === tail.layout.y && layout.x > tail.layout.x);
    savedTails.set(key, { lastIndex: entry.runIndex, layout: isLater ? layout : tail.layout });
  }
  const ids = new Map<string, string>();
  const blocks = entries.map((entry): Block => {
    const { declaration, parent, component, owner, runLength, runIndex } = entry;
    const container = componentCall(statements.get(owner) ?? "");
    const columns = container?.name === "Row" ? Math.min(6, runLength)
      : container?.name === "Grid" ? Math.max(1, Math.min(6, Math.round(Number(container.args[1]) || 2))) : 1;
    const width = Math.floor(24 / columns);
    let initialLayout = { x: (runIndex % columns) * width, y: Math.floor(runIndex / columns) * 10, w: width, h: 10 };
    const tail = savedTails.get(canvasRunKey(entry));
    if (tail && runIndex > tail.lastIndex) {
      const y = Math.min(MAX_RESEARCH_CANVAS_LAYOUT_Y, tail.layout.y + runIndex - tail.lastIndex);
      const x = y === tail.layout.y ? tail.layout.x : 0;
      initialLayout = { x, y, w: 24 - x, h: 10 };
    }
    const previous = prior.get(declaration);
    const extra = metadata?.get(declaration);
    const id = previous?.id ?? extra?.id ?? crypto.randomUUID();
    ids.set(declaration, id);
    const displayedHeading = heading(statements.get(declaration)!, component);
    const former = before.get(declaration);
    const changedHeading = former && displayedHeading && displayedHeading !== heading(former, component);
    const title = extra?.title ?? (changedHeading ? displayedHeading : previous?.title)
      ?? displayedHeading ?? componentTitles[component] ?? component;
    const block: Block = {
      layout: initialLayout, pinned: false, ...previous, ...extra,
      id, title: title.slice(0, 200), declaration, parentId: parent ? ids.get(parent) : undefined,
    };
    delete block.program;
    delete block.state;
    return block;
  });
  return { ...snapshot, program: serialize(statements), blocks };
}

/** Model-only collision scope mirrors each projected child slot/run, not just parentId. */
export function canvasGridBlocks(snapshot: Snapshot): Block[] {
  const entries = locations(canvasStatements(snapshot.program ?? ""));
  const scopes = new Map(entries.map(entry => [entry.declaration, canvasRunKey(entry)]));
  return snapshot.blocks.map(block => ({ ...block, parentId: scopes.get(block.declaration ?? "") ?? block.parentId }));
}

export const legacyToolPrefix = "canvas_legacy_";

function legacyPrefix(id: string) {
  return "saved_" + [...id].map(char => char.codePointAt(0)!.toString(16)).join("_") + "_";
}

export function isLegacyCanvasBlock(block: Block): boolean {
  return !!block.declaration?.startsWith(legacyPrefix(block.id));
}

export function canvasProgramTicker(program?: string): string {
  const source = canvasStatements(program ?? "").get("$ticker");
  if (!source) return "";
  const expression = parseExpression(tokenize(source));
  return expression.k === "Str" ? canvasCommonTicker({ ticker: expression.v }) : "";
}

export function canvasTicker(snapshot: Snapshot, frozen = false): string {
  return canvasCommonTicker(snapshot, frozen) || canvasProgramTicker(snapshot.program);
}

function legacyTickerBinding(block: Block): string {
  return `$${legacyPrefix(block.id)}ticker`;
}

export function canvasStateForSave(snapshot: Snapshot, state: Record<string, unknown>): Record<string, unknown> {
  const saved = { ...state };
  for (const block of snapshot.blocks) {
    if (block.linked !== false && block.query && block.query.type !== "fred" && isLegacyCanvasBlock(block)) {
      delete saved[legacyTickerBinding(block)];
    }
  }
  return saved;
}

export function canonicalCanvasSnapshot<T extends Snapshot>(snapshot: T): T {
  const normalized = normalizeCanvasTicker(snapshot);
  const defaultTicker = canvasCommonTicker(normalized) ? "" : canvasProgramTicker(normalized.program);
  const state = normalized.state ?? (defaultTicker ? {} : undefined);
  if (!state) return normalized;
  const saved = canvasStateForSave(normalized, state);
  if (defaultTicker) saved.$ticker = defaultTicker;
  return { ...normalized, state: saved };
}

export function canvasInitialState(snapshot: Snapshot, frozen: boolean): Record<string, unknown> {
  const state = { ...snapshot.state };
  const declarations = canvasStatements(snapshot.program ?? "");
  const ticker = canvasTicker(snapshot, frozen);
  const legacyTicker = frozen ? snapshot.ticker ?? ticker : ticker;
  if (ticker) state.$ticker = ticker;

  for (const block of snapshot.blocks) {
    if (!block.query || block.query.type === "fred") continue;
    const name = legacyTickerBinding(block);
    if (!declarations.has(name)) continue;
    const linked = block.linked !== false && legacyTicker;
    if (!frozen || state[name] === undefined) state[name] = linked || block.query.ticker;
  }
  return state;
}

export function materializeCanvas(snapshot: Snapshot, frozen = false): Snapshot {
  if (snapshot.program !== undefined) return snapshot;
  const statements = new Map<string, string>();
  const state = { ...snapshot.state };
  const legacyTicker = frozen ? snapshot.ticker ?? canvasTicker(snapshot, true) : "";
  const ordered = [...snapshot.blocks].sort((a, b) => a.layout.y - b.layout.y || a.layout.x - b.layout.x);
  const blocks = ordered.map(({ program, state: localState, ...block }) => {
    const original = canvasStatements(program ?? "");
    const prefix = legacyPrefix(block.id);
    const names = new Map([...original.keys()].map(name => [name, name.startsWith("$") ? `$${prefix}${name.slice(1)}` : `${prefix}${name}`]));
    const declaration = names.get("root") ?? `${prefix}root`;
    for (const [name, value] of original) {
      let expression = rewriteCanvasReferences(value, names);
      if (block.query && componentCall(expression)?.name === "Query") {
        expression = expression.replace(/^(Query\s*\(\s*)["'](?:technical_analysis_chart|research_canvas_sec|research_canvas_fred|desk_sec|desk_fred)["']/, (_, start: string) => start + JSON.stringify(legacyToolPrefix + block.id));
      }
      statements.set(names.get(name)!, expression);
    }
    if (!names.has("root")) {
      const fallback = [...original].find(([, value]) => researchCanvasBlockComponents.has(componentCall(value)?.name ?? ""));
      statements.set(declaration, fallback
        ? `Col([${names.get(fallback[0])}])`
        : 'Col([Text("저장된 블록을 표시할 수 없습니다.")])');
    }
    for (const [name, value] of Object.entries(localState ?? {})) {
      const renamed = names.get(name);
      if (renamed) state[renamed] = value;
    }
    const tickerBinding = names.get("$ticker");
    if (tickerBinding && block.query && block.query.type !== "fred") {
      if (block.linked === false) state[tickerBinding] = block.query.ticker;
      else if (frozen) state[tickerBinding] = legacyTicker || block.query.ticker;
      else delete state[tickerBinding];
    }
    return { ...block, declaration, parentId: undefined };
  });
  statements.set("root", `Col([${blocks.map(block => block.declaration).join(", ")}])`);
  return { ...snapshot, program: serialize(statements), state, blocks };
}

export function extractBlockProgram(snapshot: Snapshot, id: string): string {
  const current = materializeCanvas(snapshot);
  const declaration = current.blocks.find(block => block.id === id)?.declaration;
  return declaration ? programForDeclaration(canvasStatements(current.program ?? ""), declaration) : "";
}

export function renderCanvasProgram(snapshot: Snapshot): string {
  const statements = canvasStatements(snapshot.program ?? "");
  // Project contiguous editable siblings into runtime-only grids. Noneditable headings,
  // controls and prose remain in their authored layout and outside grid coordinates.
  const byDeclaration = new Map(snapshot.blocks.map(block => [block.declaration, block.id]));
  const order = new Map(orderedCanvasGridIds(snapshot.blocks).map((id, index) => [id, index]));
  for (const [owner, expression] of [...statements]) {
    const horizontal = componentCall(expression)?.name === "Row";
    let updated = expression;
    for (const slot of childSlots(expression)) {
      const items: string[] = [];
      for (let index = 0; index < slot.items.length;) {
        const name = slot.items[index];
        if (!byDeclaration.has(name)) { items.push(name); index++; continue; }
        const group: string[] = [];
        while (index < slot.items.length && byDeclaration.has(slot.items[index])) group.push(slot.items[index++]);
        // A runtime grid is always vertical. Give each Row child its own grid,
        // honoring saved layout-only reorders within each contiguous run.
        const grids = horizontal
          ? group.sort((a, b) => order.get(byDeclaration.get(a)!)! - order.get(byDeclaration.get(b)!)!).map(name => [name])
          : [group];
        for (const members of grids) {
          let grid = `_canvas_grid_${owner}_${slot.index}_${items.length}`;
          while (statements.has(grid)) grid += "_";
          statements.set(grid, `CanvasGrid(${JSON.stringify(members.map(name => byDeclaration.get(name)))}, [${members.join(", ")}])`);
          items.push(grid);
        }
      }
      updated = replaceSlot(updated, slot.index, items);
    }
    // Keep the original declaration and its children. The surrounding grid
    // supplies the React boundary with the saved block ID and title.
    const call = componentCall(updated);
    if (call?.name === "CanvasItem" && byDeclaration.has(owner)) {
      updated = `Col(${call.args[2] ?? "[]"}, 0)`;
    }
    statements.set(owner, updated);
  }
  return serialize(statements);
}

export function appendCanvasReferences(program: string, parentDeclaration: string | undefined, names: string[]): string {
  const statements = canvasStatements(program || "root = Col([])");
  const parent = parentDeclaration ?? "root";
  const value = statements.get(parent) ?? "";
  const slot = childSlots(value)[0];
  if (!slot) throw new Error("이 블록은 다른 블록을 포함할 수 없습니다.");
  statements.set(parent, replaceSlot(value, slot.index, [...slot.items, ...names]));
  return serialize(statements);
}

function canvasDropSlot(value: string) {
  const component = componentCall(value)?.name;
  if (component && researchCanvasDropContainers.has(component)) return childSlots(value)[0];
}

export function canNestCanvasBlock(snapshot: Snapshot, id: string): boolean {
  const declaration = snapshot.blocks.find(block => block.id === id)?.declaration;
  const value = declaration ? canvasStatements(snapshot.program ?? "").get(declaration) : undefined;
  return Boolean(value && canvasDropSlot(value));
}

/** Write one editable run's visible order into its slot, leaving the other runs and literals in place. */
function orderCanvasRun(statements: Map<string, string>, locations: Location[], run: Location, blocks: Block[]) {
  const names = new Set(locations.filter(entry => entry.owner === run.owner && entry.slot === run.slot && entry.run === run.run)
    .map(entry => entry.declaration));
  const members = blocks.filter(block => names.has(block.declaration ?? ""));
  if (members.length !== names.size) return;
  const namesById = new Map(members.map(block => [block.id, block.declaration!]));
  const order = orderedCanvasGridIds(members);
  const expression = statements.get(run.owner)!;
  const slot = childSlots(expression).find(item => item.index === run.slot)!;
  let index = 0;
  const items = slot.items.map(item => names.has(item) ? namesById.get(order[index++])! : item);
  statements.set(run.owner, replaceSlot(expression, slot.index, items));
}

export function visibleCanvasSiblings(snapshot: Snapshot, id: string): string[] {
  const grid = canvasGridBlocks(snapshot);
  const source = grid.find(block => block.id === id);
  return source ? orderedCanvasGridIds(grid.filter(block => block.parentId === source.parentId)) : [];
}

function autoLayout(component: "Row" | "Col", items: string[]) {
  const children = `[${items.join(", ")}]`;
  return component === "Row" ? `Row(${children}, 4, "start", "start", true)` : `Col(${children})`;
}

function wrapPair(statements: Map<string, string>, component: "Row" | "Col", items: string[]) {
  let index = 1;
  const prefix = `_canvas_auto_${component.toLowerCase()}_`;
  while (statements.has(prefix + index)) index++;
  const name = prefix + index;
  statements.set(name, autoLayout(component, items));
  return name;
}

/** Only collapse untouched, editor-created containers along the vacated branch. */
function collapseAutoLayouts(snapshot: Snapshot, statements: Map<string, string>, owner: string, created?: string) {
  const metadata = new Map<string, Partial<Block>>();
  while (/^_canvas_auto_(row|col)_\d+$/.test(owner)) {
    const wrapper = snapshot.blocks.find(block => block.declaration === owner);
    const expression = statements.get(owner) ?? "";
    const items = childSlots(expression)[0]?.items;
    const component = owner.startsWith("_canvas_auto_row_") ? "Row" : "Col";
    if (!wrapper || wrapper.pinned || !items || items.length > 1 || expression !== autoLayout(component, items)) break;
    const [survivor] = items;
    if (survivor && survivor !== created) {
      const child = snapshot.blocks.find(block => block.declaration === survivor);
      if (!child || child.pinned) break;
    }
    // A drop next to the old parent can itself change that parent's owner.
    const references = [...statements].filter(([, value]) => value.includes(owner) && declarationReferences(value).includes(owner));
    if (references.length !== 1) break;
    const [parent, value] = references[0];
    const slot = childSlots(value).find(slot => slot.items.includes(owner));
    if (!slot) break;
    const siblings = slot.items.flatMap(name => name === owner ? items : [name]);
    statements.set(parent, replaceSlot(value, slot.index, siblings));
    statements.delete(owner);
    if (survivor) metadata.set(survivor, { layout: wrapper.layout });
    owner = parent;
  }
  return metadata;
}

export function moveCanvasBlock(snapshot: Snapshot, id: string, targetId: string | undefined, position: CanvasDropPosition): Snapshot {
  const current = materializeCanvas(snapshot);
  const source = current.blocks.find(block => block.id === id);
  const target = current.blocks.find(block => block.id === targetId);
  if (!source?.declaration || source.pinned || source.id === targetId || (targetId && !target)) return current;
  // Reject cycles before touching either list. Moving a parent moves its declarations as a group.
  for (let ancestor = target; ancestor; ancestor = current.blocks.find(block => block.id === ancestor?.parentId)) {
    if (ancestor.id === id) return current;
  }
  const statements = canvasStatements(current.program ?? "");
  const previousSize = statements.size;
  const entries = locations(statements);
  const from = entries.find(entry => entry.declaration === source.declaration);
  const to = entries.find(entry => entry.declaration === target?.declaration);
  if (!from || (target && !to) || (!target && position !== "inside")) return current;
  const nesting = position === "inside" || !to;
  const destination = nesting ? target?.declaration ?? "root" : to.owner;
  const destinationValue = statements.get(destination) ?? "";
  const destinationSlot = nesting
    ? target ? canvasDropSlot(destinationValue) : childSlots(destinationValue)[0]
    : childSlots(destinationValue).find(item => item.index === to.slot);
  if (!destinationSlot) return current;
  const row = componentCall(destinationValue)?.name === "Row";
  const horizontal = position === "left" || position === "right";
  const vertical = position === "above" || position === "below";
  const wrap = horizontal && !row ? "Row" : vertical && row ? "Col" : undefined;
  if (wrap && target?.pinned) return current;
  const after = position === "after" || position === "right" || position === "below";
  // An append joins only the last editable run, if the slot ends in one.
  const targetRun = nesting
    ? entries.find(entry => entry.owner === destination && entry.slot === destinationSlot.index
      && entry.declaration === destinationSlot.items.at(-1))
    : to;
  if (!wrap && targetRun && from.owner === targetRun.owner && from.slot === targetRun.slot && from.run === targetRun.run) {
    const grid = canvasGridBlocks(current);
    const siblings = visibleCanvasSiblings(current, id);
    const insertion = nesting ? siblings.length : siblings.indexOf(targetId!) + Number(after);
    const layouts = reorderCanvasGrid(grid, id, insertion - Number(siblings.indexOf(id) < insertion));
    if (!layouts) return current;
    const members = new Set(siblings);
    const reordered = current.blocks.map(block => members.has(block.id) ? { ...block, layout: layouts.get(block.id)! } : block);
    orderCanvasRun(statements, entries, from, reordered);
    return indexCanvasProgram({ ...current, blocks: reordered }, serialize(statements));
  }

  orderCanvasRun(statements, entries, from, current.blocks);
  if (targetRun) orderCanvasRun(statements, entries, targetRun, current.blocks);

  const fromValue = statements.get(from.owner)!;
  const fromSlot = childSlots(fromValue).find(slot => slot.index === from.slot)!;
  statements.set(from.owner, replaceSlot(fromValue, from.slot, fromSlot.items.filter(name => name !== from.declaration)));
  const value = statements.get(destination)!;
  const slot = childSlots(value).find(item => item.index === destinationSlot.index)!;
  const items = [...slot.items];
  const index = nesting ? items.length : items.indexOf(to.declaration);
  let wrapper: string | undefined;
  if (wrap && to) {
    const pair = after ? [to.declaration, from.declaration] : [from.declaration, to.declaration];
    wrapper = wrapPair(statements, wrap, pair);
    items.splice(index, 1, wrapper);
  } else {
    items.splice(index + Number(after), 0, from.declaration);
  }
  if (destination === from.owner && slot.index === from.slot
    && items.length === fromSlot.items.length && items.every((item, index) => item === fromSlot.items[index])) {
    return current;
  }
  statements.set(destination, replaceSlot(value, slot.index, items));
  const metadata = collapseAutoLayouts(current, statements, from.owner, wrapper);
  const program = serialize(statements);
  if (program.length > MAX_RESEARCH_CANVAS_PROGRAM_LENGTH
    || (wrapper && current.blocks.length >= MAX_RESEARCH_CANVAS_BLOCKS && statements.size > previousSize)) return current;
  const next = indexCanvasProgram(current, program, metadata);
  const previousGrid = canvasGridBlocks(current);
  const nextGrid = canvasGridBlocks(next);
  const originalScope = new Map(previousGrid.map(block => [block.id, block.parentId]));
  const sourceScope = originalScope.get(id);
  const destinationScope = nextGrid.find(block => block.id === id)?.parentId;
  const affectedScopes = new Set([destinationScope]);
  // A promoted child inherits its wrapper's saved position. Repacking its
  // untouched outer run in program order would undo prior layout-only edits.
  if (wrapper && !metadata.has(wrapper)) affectedScopes.add(nextGrid.find(block => block.declaration === wrapper)?.parentId);
  for (const block of nextGrid) {
    if (originalScope.get(block.id) === sourceScope && !metadata.has(block.declaration!)) affectedScopes.add(block.parentId);
  }
  const modified = nextGrid.filter(block => affectedScopes.has(block.parentId));
  const positions = packCanvasGrid(modified.map((block, index) => ({
    ...block, layout: { ...block.layout, x: 0, y: index * 4 },
  })));
  return { ...next, blocks: next.blocks.map(block => {
    const layout = positions.get(block.id);
    return layout ? { ...block, layout } : block;
  }) };
}

export function moveCanvasBlockOneStep(snapshot: Snapshot, id: string, direction: "up" | "down"): Snapshot {
  const current = materializeCanvas(snapshot);
  const source = current.blocks.find(block => block.id === id);
  if (!source?.declaration || source.pinned) return current;
  const siblings = visibleCanvasSiblings(current, id);
  const offset = direction === "up" ? -1 : 1;
  const targetId = siblings[siblings.indexOf(id) + offset];
  return targetId ? moveCanvasBlock(current, id, targetId, direction === "up" ? "before" : "after") : current;
}

export function removeCanvasBlock(snapshot: Snapshot, id: string): Snapshot {
  const current = materializeCanvas(snapshot);
  const statements = canvasStatements(current.program ?? "");
  const declaration = current.blocks.find(block => block.id === id)?.declaration;
  const location = locations(statements).find(entry => entry.declaration === declaration);
  if (!location) return current;
  const value = statements.get(location.owner)!;
  const slot = childSlots(value).find(item => item.index === location.slot)!;
  const expression = replaceSlot(value, slot.index, slot.items.filter(name => name !== declaration));
  const updated = canvasStatements(mergeStatements(current.program ?? "", `${location.owner} = ${expression}`));
  const metadata = collapseAutoLayouts(current, updated, location.owner);
  return indexCanvasProgram(current, serialize(updated), metadata);
}

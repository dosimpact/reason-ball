import { rsiReadings } from "@/shared/lib/canvas-rsi";
import { createParser, evaluate, parseExpression, tokenize, walkAST, type EvaluationContext } from "@openuidev/lang-core";
import { OpenuiSystemPromptSpec, savedOpenuiSchema } from "@/shared/config";
import { functions as openuiFunctions } from "@/shared/lib/openui-functions";
import { queryEvidence, queryResultMetadata } from "./canvas-evidence";
import { canvasBlockPresentation, canvasStatements, declarationReferences, legacyToolPrefix, extractBlockProgram } from "./canvas-program";
import { canvasQueryKey, researchCanvasQuery, type Block, type Snapshot } from "./research-canvas";

const parser = createParser(savedOpenuiSchema, OpenuiSystemPromptSpec.root);

export function bindingValue(value: unknown): unknown {
  return value && typeof value === "object" && "value" in value ? value.value : value;
}

type Functions = EvaluationContext["functions"];
const canvasQueryFunctions = Object.fromEntries(Object.entries(savedOpenuiSchema.functions).flatMap(([name, signature]) => {
  const fn = openuiFunctions.find(definition => definition.name === name)?.fn;
  return typeof fn === "function" ? [[name, { ...signature, fn }]] : [];
}));

function queryDependencies(program: string) {
  const parents = new Map<string, string[]>();
  const queries = [];
  for (const [name, value] of canvasStatements(program)) {
    if (/^Query\s*\(/.test(value)) queries.push(name);
    for (const ref of declarationReferences(value)) {
      const dependents = parents.get(ref) ?? [];
      dependents.push(name);
      parents.set(ref, dependents);
    }
  }
  return { parents, queries };
}

function dependentDeclarations(parents: Map<string, string[]>, queries: string[]) {
  const dependent = new Set(queries);
  for (const name of dependent) {
    for (const parent of parents.get(name) ?? []) dependent.add(parent);
  }
  return dependent;
}

export function declarationsWithQueries(program: string) {
  const { parents, queries } = queryDependencies(program);
  return dependentDeclarations(parents, queries);
}

export function evaluateCanvasQueries(program: string, state: Record<string, unknown>, results: Record<string, unknown>, functions: Functions = canvasQueryFunctions) {
  const declarations = canvasStatements(program);
  const parsed = parser.parse(program);
  const queries = new Map(parsed.queryStatements.map(item => [item.statementId, item]));
  const visiting = new Set<string>();
  const context: EvaluationContext = {
    functions,
    getState: name => bindingValue(Object.hasOwn(state, name) ? state[name] : parsed.stateDeclarations[name]),
    resolveRef(name): unknown {
      if (visiting.has(name)) return undefined;
      visiting.add(name);
      try {
        const item = queries.get(name);
        if (item) {
          const resolved = resolveQuery(item);
          return resolved && Object.hasOwn(results, resolved.key) ? results[resolved.key]
            : item.defaultsAST && evaluate(item.defaultsAST, context);
        }
        const value = declarations.get(name);
        return value ? evaluate(parseExpression(tokenize(value)), context) : undefined;
      } finally { visiting.delete(name); }
    },
  };
  function resolveQuery(item: (typeof parsed.queryStatements)[number]) {
    if (!item.complete || !item.toolAST) return undefined;
    const tool = evaluate(item.toolAST, context);
    const args = (item.argsAST ? evaluate(item.argsAST, context) : null) ?? {};
    if (typeof tool !== "string" || !tool || typeof args !== "object" || Array.isArray(args)) return undefined;
    const argumentsRecord = args as Record<string, unknown>;
    return { statementId: item.statementId, tool, args: argumentsRecord, key: canvasQueryKey(tool, argumentsRecord) };
  }
  return parsed.queryStatements.map(resolveQuery);
}

/** Select only the results addressed by the program's currently evaluated queries. */
export function currentCanvasQueryResults(
  program: string, state: Record<string, unknown>, results: Record<string, unknown>, functions?: Functions,
): Record<string, unknown> | undefined {
  const queries = evaluateCanvasQueries(program, state, results, functions);
  if (queries.some(query => !query || !Object.hasOwn(results, query.key))) return undefined;
  return Object.fromEntries(queries.map(query => [query!.key, results[query!.key]]));
}

export function blockQueryContext(
  block: Block, snapshot: Snapshot, state: Record<string, unknown>, results: Record<string, unknown> = {}, functions?: Functions,
) {
  const program = extractBlockProgram(snapshot, block.id);
  if (!program) return undefined;
  for (const resolved of evaluateCanvasQueries(program, state, results, functions)) {
    if (!resolved) continue;
    const { tool, args, key } = resolved;
    const type = (tool === "technical_analysis_chart" || tool === "research_canvas_volume_profile") ? "price"
      : tool === "research_canvas_sec" || tool === "desk_sec" ? "sec"
      : tool === "research_canvas_fred" || tool === "desk_fred" ? "fred"
      : tool === legacyToolPrefix + block.id ? block.query?.type
      : undefined;
    if (!type) continue;
    const chartDefaults = { interval: "1d", count: 120, instances: "[]" };
    const raw = {
      ...block.query, ...(tool === "technical_analysis_chart" || tool === "research_canvas_volume_profile" ? chartDefaults : {}),
      ...args,
    };
    const params = researchCanvasQuery.safeParse({
      ...raw, type,
      ...(typeof raw.count === "string" && /^\d+$/.test(raw.count) ? { count: Number(raw.count) } : {}),
    });
    if (params.success) return { query: params.data, key };
  }
}

type ResolvedQuery = NonNullable<ReturnType<typeof evaluateCanvasQueries>[number]>;

function actualArguments(query: ResolvedQuery, block?: Block) {
  if (!block?.query) return query.args;
  const parsed = researchCanvasQuery.safeParse({ ...block.query, ...query.args, type: block.query.type });
  const { type, ...args } = parsed.success ? parsed.data : block.query;
  return type === "price" ? { ...args, schema_version: 2 } : args;
}

export function canvasPanelEvidence(
  program: string, state: Record<string, unknown>, results: Record<string, unknown>, blocks: Snapshot["blocks"], frozen: boolean,
) {
  const seen = new Set<string>();
  return evaluateCanvasQueries(program, state, results).flatMap(query => {
    if (!query || seen.has(query.key)) return [];
    seen.add(query.key);
    const legacyBlock = blocks.find(candidate => legacyToolPrefix + candidate.id === query.tool);
    const savedLegacy = frozen && !Object.hasOwn(results, query.key) && legacyBlock?.data !== undefined ? legacyBlock : undefined;
    const metadata = queryResultMetadata(results[query.key] ?? savedLegacy?.data);
    return [{
      query,
      args: actualArguments(query, legacyBlock),
      sources: metadata.sources,
      source: metadata.source ?? savedLegacy?.source,
      sourceUrl: metadata.sourceUrl ?? savedLegacy?.sourceUrl,
      asOf: metadata.asOf ?? savedLegacy?.asOf,
      fetchedAt: metadata.fetchedAt ?? savedLegacy?.fetchedAt,
      receivedAt: metadata.receivedAt,
      available: !!savedLegacy || Object.hasOwn(results, query.key),
    }];
  });
}

export function compactQueryEvidence(entry: ReturnType<typeof canvasPanelEvidence>[number]) {
  const source = entry.source ?? entry.sources[0]?.name;
  const sourceUrl = entry.sourceUrl ?? entry.sources[0]?.url;
  return source || sourceUrl || entry.asOf ? { source, sourceUrl, asOf: entry.asOf } : undefined;
}

export function canvasQueryBlockers(
  { snapshot, primaryQuery, comparisonQuery }: { snapshot: Snapshot; primaryQuery?: string; comparisonQuery?: string },
  state: Record<string, unknown>, results: Record<string, unknown>, failures: ReadonlySet<string>,
) {
  const missing = evaluateCanvasQueries(snapshot.program ?? "", state, results).filter(query =>
    query !== undefined).filter(query => !Object.hasOwn(results, query.key));
  const panels = new Map<string, { block: Block; label: string; failed: string[]; pending: string[] }>();
  if (!missing.length) return panels;
  const presentation = canvasBlockPresentation(snapshot);
  const { parents } = queryDependencies(snapshot.program ?? "");
  for (const query of missing) {
    const ownerQuery = query.statementId === comparisonQuery && primaryQuery ? primaryQuery : query.statementId;
    const dependents = dependentDeclarations(parents, [ownerQuery]);
    const affected = snapshot.blocks.filter(block => block.declaration && dependents.has(block.declaration));
    const containers = new Set(affected.flatMap(block => presentation.get(block.id)?.ancestors.map(parent => parent.id) ?? []));
    for (const block of affected) {
      if (containers.has(block.id)) continue;
      let status = panels.get(block.id);
      if (!status) {
        const ancestors = presentation.get(block.id)?.ancestors ?? [];
        const titles = [...ancestors].reverse().concat(block).map(item => presentation.get(item.id)?.displayTitle ?? item.title);
        const label = titles.filter((title, index) => title !== titles[index - 1]).join(" · ");
        status = { block, label, failed: [], pending: [] };
        panels.set(block.id, status);
      }
      status[failures.has(query.key) ? "failed" : "pending"].push(query.statementId);
    }
  }
  return panels;
}

export function matchingRsiPeriods(program: string, queryId: string, state: Record<string, unknown>) {
  const statements = canvasStatements(program);
  const periods = new Set<number>();
  for (const source of statements.values()) {
    if (!source.includes("ResearchCanvasRsi")) continue;
    walkAST(parseExpression(tokenize(source)), node => {
      if (node.k !== "Comp" || node.name !== "ResearchCanvasRsi") return;
      const [data, input] = node.args;
      if (data?.k !== "Ref" || data.n !== queryId) return;
      const value = input?.k === "StateRef"
        ? bindingValue(state[input.n] ?? Number(statements.get(input.n)))
        : input?.k === "Num" ? input.v : undefined;
      if (typeof value === "number" && Number.isInteger(value) && value >= 2 && value <= 50) periods.add(value);
    });
  }
  return [...periods];
}

/** Read only trusted connector results currently referenced by this block's program. */
export function blockEvidence(program: string, state: Record<string, unknown>, results: Record<string, unknown>, functions?: Functions) {
  if (!program) return [];
  const evidence = [];
  const seen = new Set<string>();
  for (const query of evaluateCanvasQueries(program, state, results, functions)) {
    if (!query || seen.has(query.key) || !Object.hasOwn(results, query.key)) continue;
    seen.add(query.key);
    const item = queryEvidence(query.tool, results[query.key]);
    if (item?.tool === "technical_analysis_chart") {
      const periods = matchingRsiPeriods(program, query.statementId, state);
      if (periods.length) item.data.rsi = rsiReadings(results[query.key], periods.slice(0, 8));
    }
    if (item) evidence.push(item);
    if (evidence.length === 3) break;
  }
  return evidence;
}

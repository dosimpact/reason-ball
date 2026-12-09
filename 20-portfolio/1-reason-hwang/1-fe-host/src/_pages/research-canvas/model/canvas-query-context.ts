import { createParser, evaluate, parseExpression, tokenize, type EvaluationContext } from "@openuidev/lang-core";
import { OpenuiSystemPromptSpec, savedOpenuiSchema } from "@/shared/config";
import { functions as openuiFunctions } from "@/shared/lib/openui-functions";
import { queryEvidence } from "./canvas-evidence";
import { canvasStatements, declarationReferences, legacyToolPrefix, extractBlockProgram } from "./canvas-program";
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

export function declarationsWithQueries(program: string) {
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
  const dependent = new Set(queries);
  for (const name of dependent) {
    for (const parent of parents.get(name) ?? []) dependent.add(parent);
  }
  return dependent;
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

/** Read only trusted connector results currently referenced by this block's program. */
export function blockEvidence(program: string, state: Record<string, unknown>, results: Record<string, unknown>, functions?: Functions) {
  if (!program) return [];
  const evidence = [];
  const seen = new Set<string>();
  for (const query of evaluateCanvasQueries(program, state, results, functions)) {
    if (!query || seen.has(query.key) || !Object.hasOwn(results, query.key)) continue;
    seen.add(query.key);
    const item = queryEvidence(query.tool, results[query.key]);
    if (item) evidence.push(item);
    if (evidence.length === 3) break;
  }
  return evidence;
}

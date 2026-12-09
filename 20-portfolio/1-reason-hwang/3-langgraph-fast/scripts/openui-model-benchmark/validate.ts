import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve } from "node:path";

const hostRequire = createRequire(resolve("package.json"));
const { createParser } = hostRequire("@openuidev/lang-core") as typeof import("@openuidev/lang-core");
const spec = hostRequire("./src/shared/config/openui/system-prompt.spec.json");
const { validateCanvasProgram } = hostRequire("./src/_pages/research-canvas/model/incremental-editing.ts");
const { validateCanvasBlockStructure } = hostRequire("./src/_pages/research-canvas/model/canvas-program.ts");

const identifier = /^[A-Za-z_][A-Za-z_0-9]*$/;
const assignmentName = /^\$?[A-Za-z_][A-Za-z_0-9]*$/;
const binary = new Set(["+", "-", "*", "/", "%", "==", "!=", ">", "<", ">=", "<=", "&&", "||"]);
const lexer = /[ \t\r]+|\/\/[^\n]*|#[^\n]*|"(?:\\[^\n]|[^"\\\n])*"|[$@]?[A-Za-z_][A-Za-z_0-9]*|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|==|!=|>=|<=|&&|\|\||[=+*\/%!?.,:<>;(){}\[\]\n-]/y;

// The host parser can recover or skip malformed input while streaming. Consume the
// entire source here so recovered punctuation and skipped prose count as failures.
function checkGrammar(source: string) {
  const tokens: { value: string; offset: number }[] = [];
  let offset = 0;
  while (offset < source.length) {
    lexer.lastIndex = offset;
    const match = lexer.exec(source);
    if (!match) return { declarations: [], errors: [`Invalid token at character ${offset + 1}`] };
    if (!/^[ \t\r#]|^\/\//.test(match[0])) tokens.push({ value: match[0], offset });
    offset = lexer.lastIndex;
  }

  const declarations: string[] = [];
  let cursor = 0;
  const peek = () => tokens[cursor]?.value ?? "";
  const take = () => tokens[cursor++]?.value ?? "";
  const consume = (value: string) => peek() === value && Boolean(take());
  const skipLines = () => { while (consume("\n")) { /* separators in nested expressions */ } };
  function fail(message: string): never {
    throw new Error(`${message} at character ${(tokens[cursor]?.offset ?? source.length) + 1}`);
  }
  function expect(value: string) {
    if (!consume(value)) fail(`Expected ${JSON.stringify(value)}`);
  }
  function sequence(end: string, item: () => void) {
    skipLines();
    while (!consume(end)) {
      item();
      skipLines();
      if (consume(end)) return;
      expect(",");
      skipLines();
    }
  }
  function expr(nested = false) {
    if (nested) skipLines();
    term(nested);
    while (true) {
      if (nested) skipLines();
      if (!binary.has(peek())) break;
      take();
      if (nested) skipLines();
      term(nested);
    }
    if (consume("?")) {
      expr(nested);
      expect(":");
      expr(nested);
    }
  }
  function term(nested: boolean) {
    if (consume("!") || consume("-") || consume("+")) {
      if (nested) skipLines();
      term(nested);
      return;
    }
    if (consume("(")) {
      expr(true);
      expect(")");
    } else if (consume("[")) {
      sequence("]", () => expr(true));
    } else if (consume("{")) {
      sequence("}", () => {
        if (!identifier.test(peek()) && !peek().startsWith('"')) fail("Expected object key");
        take();
        skipLines();
        expect(":");
        expr(true);
      });
    } else if (/^(?:["\d]|\.\d|[$@]?[A-Za-z_])/.test(peek())) {
      const value = take();
      if (value.startsWith("@") || (identifier.test(value) && peek() === "(")) {
        expect("(");
        sequence(")", () => expr(true));
      }
    } else {
      fail("Expected expression");
    }
    while (true) {
      if (consume(".")) {
        if (!identifier.test(peek()) && !peek().startsWith('"')) fail("Expected member name");
        take();
      } else if (consume("[")) {
        expr(true);
        expect("]");
      } else {
        return;
      }
    }
  }
  try {
    skipLines();
    while (peek()) {
      if (!assignmentName.test(peek())) fail("Expected a declaration name");
      declarations.push(take());
      expect("=");
      expr();
      if (peek() && !consume("\n") && !consume(";")) fail("Expected a declaration separator");
      skipLines();
    }
    if (!declarations.length) fail("Expected at least one declaration");
    return { declarations, errors: [] };
  } catch (error) {
    return { declarations, errors: [(error as Error).message] };
  }
}

function inspect(source: string, candidate: string | null, mode: "create" | "edit") {
  const { declarations, errors: grammar } = checkGrammar(source);
  const result = { grammar, catalog: [] as string[], references: [] as string[], contract: [] as string[] };
  if (grammar.length || candidate === null) return result;
  if (new Set(declarations).size !== declarations.length) result.contract.push("Declaration names must be unique");
  if (mode === "create" && declarations[0] !== "root") result.contract.push("Root declaration must be first");
  const parsed = createParser(spec.schema, spec.root).parse(candidate);
  result.grammar.push(...(parsed.meta.incomplete ? ["Host parser: incomplete program"] : []));
  result.catalog.push(...parsed.meta.errors.filter(error => error.code !== "no-root").map(error => JSON.stringify(error)));
  result.references.push(...parsed.meta.unresolved.map(name => `Unresolved reference: ${name}`));
  if (!parsed.root) result.contract.push("Missing root component");
  if (mode === "edit" && Object.values(result).every(errors => !errors.length)) {
    try {
      validateCanvasProgram(candidate);
      validateCanvasBlockStructure(candidate);
    } catch (error) {
      result.contract.push((error as Error).message);
    }
  }
  return result;
}

const input = JSON.parse(readFileSync(0, "utf8"));
console.log(JSON.stringify(inspect(input.source, input.candidate, input.mode)));

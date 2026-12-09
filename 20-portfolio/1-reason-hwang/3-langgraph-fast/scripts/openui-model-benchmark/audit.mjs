import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { isDeepStrictEqual } from "node:util";

const hostRequire = createRequire(resolve("package.json"));
const { createParser, evaluate, evaluateElementProps, parseExpression, split, tokenize } = hostRequire("@openuidev/lang-core");
const spec = hostRequire("./src/shared/config/openui/system-prompt.spec.json");
const { functions } = hostRequire("./src/shared/lib/openui-functions/index.ts");
const runtimeFunctions = Object.fromEntries(functions.map(({ name, fn }) => [name, { ...spec.schema.functions[name], fn }]));
const { canvasStatements } = hostRequire("./src/_pages/research-canvas/model/canvas-program.ts");
const { processResearchCanvasDraft } = hostRequire("./src/_pages/research-canvas/model/draft-validation.ts");

function display(program, overrides = {}) {
  const parsed = createParser(spec.schema, spec.root).parse(program);
  const declarations = new Map(split(tokenize(program)).map(({ id, tokens }) => [id, parseExpression(tokens)]));
  const state = { ...parsed.stateDeclarations, ...overrides };
  const ctx = {
    functions: runtimeFunctions,
    getState: name => state[name],
    resolveRef: name => declarations.has(name) ? evaluate(declarations.get(name), ctx) : undefined,
  };
  const evalContext = { ctx, library: { components: {} }, store: null };
  const components = [];
  function visit(value) {
    if (Array.isArray(value)) {
      value.forEach(visit);
    } else if (value?.type === "element") {
      const node = evaluateElementProps(value, evalContext);
      components.push(node);
      Object.values(node.props).forEach(visit);
    }
  }
  visit(parsed.root);
  return {
    components, state, value: ctx.resolveRef,
    props: kind => components.find(node => node.typeName === kind)?.props,
    text: components.filter(node => ["Title", "Text", "Caption", "Label"].includes(node.typeName))
      .map(node => node.props.text).join(" "),
  };
}

function restoredPatch(source, test) {
  const initial = processResearchCanvasDraft({
    mode: "validate", document: { id: "benchmark", title: test.id, program: test.program, blocks: [], conversation: [] },
  });
  const targets = Array.isArray(test.target) ? test.target : [test.target];
  const selectedIds = targets.map(target => initial.blocks.find(block => block.declaration === target)?.id);
  if (selectedIds.some(id => !id)) throw new Error("Target is missing from the Host block index");
  const patches = [{ type: "patch", program: source, selectedIds }];
  const staged = processResearchCanvasDraft({
    mode: "stage", document: initial, selectedIds, edits: [{ kind: "update", patches }],
  });
  const committed = processResearchCanvasDraft({
    mode: "commit", document: initial, selectedIds, patches,
    turn: { id: "turn-1", status: "complete", question: test.question, answer: "수정했습니다." },
  });
  const restored = processResearchCanvasDraft({ mode: "validate", document: JSON.parse(JSON.stringify(committed)) });
  const before = canvasStatements(initial.program);
  const after = canvasStatements(restored.program);
  const unchanged = [...before].every(([name, value]) => targets.includes(name) || after.get(name) === value);
  if (!unchanged || before.size !== after.size || staged.program !== restored.program ||
      !isDeepStrictEqual(initial.state, restored.state) || restored.conversation[0]?.id !== "turn-1") {
    throw new Error("Host round trip changed declarations outside the targets, state, or conversation");
  }
  return restored.program;
}

function checkCase(test, source, program) {
  const view = display(program);
  const evidence = test.evidence;
  const table = view.props("Table");
  const fail = [];
  const check = (condition, issue) => { if (!condition) fail.push(issue); };
  const same = isDeepStrictEqual;
  const chartMatches = (view, fixed, keys) => {
    const props = view.props("Chart");
    return Boolean(props && props.type === keys[0] && same([props.x, ...props.series], keys.slice(1)) && same(props.data, fixed));
  };
  switch (test.id) {
    case "table-basic":
      check(same(table?.rows, evidence.rows), "table data");
      const labels = [view.text, ...(table?.columns ?? [])].join(" ");
      check(labels.includes("2025") && labels.includes(evidence.unit), "period or unit");
      break;
    case "table-dynamic":
    case "stress-long-table": {
      const expected = evidence.rows.map(row => Object.values(row).map(value => value ?? "미공개"));
      check(same(table?.rows, expected), "table data, order or nulls");
      check(same(view.value("rows"), evidence.rows), "rows declaration");
      check(source.includes("@Each("), "Each");
      check(view.text.includes("십억 USD") && view.text.includes("%"), "units");
      break;
    }
    case "chart-reactive": {
      const selected = view.props("Select");
      check(selected?.value === "ALFA" && view.state.$ticker === "ALFA", "default ticker");
      for (const ticker of ["ALFA", "BETA"]) {
        const switched = display(program, { $ticker: ticker });
        const plot = switched.props("Chart");
        const rows = plot?.data?.map(row => ({ month: row[plot.x], value: row[plot.series[0]] }));
        check(plot?.type === "line" && same(rows, evidence[ticker]), `chart data for ${ticker}`);
      }
      check(view.text.includes(evidence.unit), "unit");
      break;
    }
    case "chart-quoted-keys":
      check(view.props("Select")?.value === "2025-Q3" && view.state.$period === "2025-Q3", "default period");
      for (const period of ["2025-Q3", "2025-Q4"]) {
        check(chartMatches(display(program, { $period: period }), evidence[period],
          ["bar", "시장 / 국가", "매출 YoY %", "영업이익 YoY %"]), `chart data/keys for ${period}`);
      }
      check(view.text.includes("%"), "unit");
      break;
    case "edit-text":
      check(view.text.includes("고용 전월보다 2.1% 늘었습니다."), "title or text");
      break;
    case "edit-chart":
    case "edit-chart-canonical":
      check(view.text.includes("월별 실적 (백만 USD)"), "chart title");
      for (const period of ["2025-Q1", "2025-Q2"]) {
        const original = display(test.program, { $period: period }).props("Chart");
        check(chartMatches(display(program, { $period: period }), original.data,
          ["bar", "월", "매출 (백만 USD)", "영업이익 (백만 USD)"]), `chart data/series for ${period}`);
      }
      break;
    case "stress-nested-edit":
      check(view.text.includes("가상 자료로, 매출과 영업이익을 함께 비교합니다."), "overview text");
      for (const period of ["2025-Q1", "2025-Q2"]) {
        const original = display(test.program, { $period: period }).props("Chart");
        const switched = display(program, { $period: period });
        check(chartMatches(switched, original.data, ["bar", "항목", "매출", "영업이익"]), `chart data for ${period}`);
        check(same(switched.props("Table")?.rows, original.data.map(row => [row.항목, row.매출, row.영업이익 ?? "미공개"])),
          `table data for ${period}`);
      }
      break;
    case "stress-workbook": {
      check(view.state.$period === "2025-Q2" && view.state.$segment === "Cloud", "default filters");
      check(view.components.filter(item => item.typeName === "Select").length === 2, "two selectors");
      const revenue = "매출 (백만 USD)";
      const profit = "영업이익 (백만 USD)";
      const month = "월 / 기준";
      const observed = [];
      for (const [period, segments] of Object.entries(evidence)) {
        for (const [segment, expected] of Object.entries(segments)) {
          const name = `${period}/${segment}`;
          const switched = display(program, { $period: period, $segment: segment });
          const plot = switched.props("Chart");
          const rows = switched.props("Table")?.rows ?? [];
          const data = plot?.data?.map(row => [row[plot.x], ...plot.series.map(series => row[series])]);
          check(plot?.type === "bar" && same(data, expected.map(row => [row[month], row[revenue], row[profit]])),
            `chart numbers/null for ${name}`);
          const tableOK = rows.length === expected.length && expected.every((row, index) => {
            const [label, sales, earnings, margin] = rows[index];
            const marginOK = !row[revenue] || row[profit] === null
              ? margin === "계산 불가"
              : Math.abs(Number.parseFloat(margin) - row[profit] / row[revenue] * 100) <= 0.051;
            const profitOK = row[profit] === null
              ? [null, "—", "결측", "미제공", "미공개"].includes(earnings)
              : row[profit] === earnings;
            return label === row[month] && sales === row[revenue] && profitOK && marginOK;
          });
          check(tableOK, `table numbers/margin for ${name}`);
          check(switched.text.includes("백만 USD"), `unit for ${name}`);
          const growth = /203(?:[.,]3+)?\s*%/.test(switched.text);
          check(segment === "Cloud" ? growth : !/[-+]?\d+(?:[.,]\d+)?\s*%/.test(switched.text),
            `revenue growth for ${name}`);
          observed.push({ period, segment, text: switched.text, table: rows, chart: data });
        }
      }
      return { checks: fail, observed };
    }
    case "advanced-reconciliation-edit": {
      const badgeText = value => value?.props?.text ?? value;
      const numberOrMissing = value => value === null || ["미공개", "—", "-"].includes(badgeText(value))
        ? null
        : Number(badgeText(value));
      for (const scenario of ["Base", "Stress"]) {
        for (const region of ["US", "EU"]) {
          for (const floor of [5, 7.5]) {
            const state = { $scenario: scenario, $region: region, $floor: floor };
            const original = display(test.program, state).value("selected");
            const switched = display(program, state);
            const plot = switched.props("Chart");
            const tables = switched.components.filter(item => item.typeName === "Table");
            const computed = original.map(row => {
              const net = row.유입 === null ? null : row.유입 - row.유출;
              return { ...row, net, status: net === null ? "미공개" : net < floor ? "경보" : net === floor ? "경계" : "정상" };
            });
            const id = `${scenario}/${region}/${floor}`;
            check(same(plot?.data?.map(row => [row[plot.x], ...(plot.series ?? []).map(dim => row[dim])]),
              computed.map(row => [row.분기, row.유입, row.유출, row.net])), `chart arithmetic ${id}`);
            const flow = tables[0]?.props.rows?.map(row => [row[0], numberOrMissing(row[3]), badgeText(row[4])]);
            check(same(flow, computed.map(row => [row.분기, row.net, row.status])), `flow table values ${id}`);
            const alerts = tables[1]?.props.rows?.filter(Array.isArray).map(row => row.map(badgeText));
            check(same(alerts, computed.filter(row => ["미공개", "경보"].includes(row.status))
              .map(row => [row.분기, row.메모, row.status, row.net === null ? "원자료 재확인" : row.net < 0 ? "현금 부족" : "한도 아래"])),
            `alerts table values ${id}`);
          }
        }
      }
      break;
    }
    case "advanced-workbook-migration": {
      const expected = JSON.parse(test.evidence.draft.split("\nsource = ").at(-1));
      const migrated = view.value("source");
      check(same(migrated, expected), "migrated source data");
      check(view.components.filter(item => item.typeName === "Chart").length === 6, "six charts");
      check(view.components.filter(item => item.typeName === "Table").length === 6, "six tables");
      break;
    }
    default:
      throw new Error(`Unknown case ${test.id}`);
  }
  return { checks: fail };
}

for (const path of process.argv.slice(2)) {
  const [header, ...records] = readFileSync(path, "utf8").trim().split("\n").map(JSON.parse);
  const cases = new Map(header.run.cases.map(test => [test.id, test]));
  for (const record of records) {
    const test = cases.get(record.case);
    const last = record.attempts.find(attempt => attempt.validation
      && Object.values(attempt.validation).every(list => !list.length));
    if (!last) continue;
    let outcome;
    let restored;
    try {
      const program = test.target ? restoredPatch(last.program, test) : last.program;
      restored = test.target ? true : undefined;
      outcome = checkCase(test, last.program, program);
    } catch (error) {
      outcome = { audit_error: error.message };
    }
    console.log(JSON.stringify({
      model: record.model, case: record.case, repetition: record.repetition, restored, ...outcome,
    }));
  }
}

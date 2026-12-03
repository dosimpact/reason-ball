import { readFile, readdir, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { commonCriteria, type cases } from "../test-assets/cases";
import { researchCanvasStarterGroups } from "../../src/_pages/research-canvas/model/starter-groups";
import {
  checkStatuses, escapeHtml, integrationLink, isRunId, readIntegrationSummary, renderIntegrationHtml, reviewCases,
  type Assessment, type Outcome, type Review,
} from "./review";

type Scenario = typeof cases[number];
type Capture = {
  data: { id: string; input: string; blocks: unknown[]; runnerError?: string };
  files: { label: string; relative: string }[];
};

type ReportCase = {
  scenario: Scenario;
  assessment?: Assessment;
  capture?: Capture;
  outcome: Outcome;
  criteria: { criterion: string; status: Outcome }[];
};

async function main() {
  const [, , runId, reviewFile] = process.argv;
  if (!isRunId(runId)) {
    throw new Error("Usage: pnpm exec tsx llm-e2e/reports/render-report.ts RUN_ID [review.json]");
  }
  const runs = fileURLToPath(new URL("./runs/", import.meta.url));
  const runDir = path.join(runs, runId);
  const review = JSON.parse(await readFile(reviewFile ?? path.join(runDir, "review.json"), "utf8")) as Review;
  if (review.runId !== runId) throw new Error("Review must identify the same run as the evidence.");
  const evidence = await readEvidence(runDir);
  const scenarios = reviewCases(review);
  const groups = new Set(scenarios.map(scenario => scenario.groupId));
  const captureCount = scenarios.filter(scenario => evidence.has(scenario.id)).length;

  const totals = { PASS: 0, PARTIAL: 0, FAIL: 0, BLOCKED: 0, UNVERIFIED: 0 };
  const byGroup = new Map<string, { label: string; counts: Record<Outcome, number> }>(
    researchCanvasStarterGroups.filter(({ id }) => groups.has(id)).map(({ id, label }) => [id, { label, counts: { ...totals } }]),
  );
  const reportCases: ReportCase[] = scenarios.map(scenario => {
    const assessment = review.assessments[scenario.id];
    const capture = evidence.get(scenario.id);
    if (capture?.data.input !== undefined && capture.data.input !== scenario.prompt) {
      throw new Error(`Captured prompt changed for ${scenario.id}`);
    }
    if (assessment) validateAssessment(scenario, assessment, capture);
    const outcome = assessment?.outcome ?? "UNVERIFIED";
    totals[outcome]++;
    byGroup.get(scenario.groupId)!.counts[outcome]++;
    const criteria = [
      ...commonCriteria.map((criterion, i) => ({ criterion, status: assessment?.shared[i] ?? "UNVERIFIED" as const })),
      ...scenario.criteria.map((criterion, i) => ({ criterion, status: assessment?.criteria[i] ?? "UNVERIFIED" as const })),
    ];
    return { scenario, assessment, capture, outcome, criteria };
  });
  const groupRows = [...byGroup.values()];
  const manualTotals = `수동 판정 ${Object.entries(totals).map(([label, count]) => `${label} ${count}`).join(" · ")}`;
  const captureTotal = `Playwright가 수집한 문항 ${captureCount}/${scenarios.length}`;
  const findings = review.findings;
  const integration = readIntegrationSummary(runs, review.integrationRunId);
  const integrationBase = `../${review.integrationRunId}`;
  const integrationMarkdown = integration ? [
    `## ${integration.title}`, "",
    `소스 커밋 \`${integration.sourceCommit}\``, "",
    "아래는 통합 동작 검증 결과입니다. LLM 문항의 내용 품질은 별도로 직접 평가했습니다.", "",
    "| 검증 | 결과 | 범위 |", "| --- | --- | --- |",
    ...integration.checks.map(({ name, result, scope }) => `| ${[name, result, scope].map(markdownCell).join(" | ")} |`), "",
    ...integration.findings.map(finding => `- ${finding}`), "",
    integration.links.map(link => `[${link.label}](${integrationLink(integrationBase, link.path)})`).join(" · "), "",
  ] : [];
  const body = [
    "# 리서치 캔버스 LLM 회귀 평가", "",
    review.environment, "", manualTotals,
    `${captureTotal} · [브라우저 실행 보고서](playwright-report/index.html)`, "",
    ...findings.map(finding => `- ${finding}`), "",
    ...integrationMarkdown,
    "| 시작 질문 그룹 | PASS | PARTIAL | FAIL | BLOCKED | UNVERIFIED |", "| --- | ---: | ---: | ---: | ---: | ---: |",
    ...groupRows.map(({ label, counts }) => `| ${label} | ${Object.values(counts).join(" | ")} |`), "",
    "| 문항 | 품질 판정 | 블록 수 | 증거 |", "| --- | --- | ---: | --- |",
    ...reportCases.map(({ scenario, outcome, capture }) => {
      const files = (capture?.files ?? []).map(file => `[${file.label}](${file.relative})`).join(" · ");
      return `| [${scenario.id}](#${scenario.id}) | ${outcome} | ${capture?.data.blocks.length ?? "—"} | ${files || "—"} |`;
    }), "",
    ...reportCases.flatMap(({ scenario, assessment, outcome, criteria }) => [
      `## ${scenario.id}`, "", `> ${scenario.prompt}`, "",
      `**${outcome}** ${assessment?.notes ?? "직접 평가 대기"}`, "",
      "| 평가 기준 | 판정 |", "| --- | --- |",
      ...criteria.map(({ criterion, status }) => `| ${markdownCell(criterion)} | ${status} |`), "",
    ]),
  ].join("\n");
  const htmlReport = renderReportHtml({
    environment: review.environment, manualTotals, captureTotal, findings, groupRows, reportCases,
    integration: integration ? renderIntegrationHtml(integration, integrationBase, "integration-title") : "",
  });
  const report = path.join(runDir, "REPORT.md");
  const html = path.join(runDir, "REPORT.html");
  await Promise.all([writeFile(report, body), writeFile(html, htmlReport)]);
  console.log(report);
  console.log(html);
  if (totals.PASS !== scenarios.length) process.exitCode = 1;
}

function markdownCell(value: string) {
  return value.replaceAll("|", "\\|").replace(/\r?\n/g, " ");
}

function statusBadge(status: Outcome) {
  return `<span class="status ${status.toLowerCase()}">${status}</span>`;
}

function renderReportHtml({ environment, manualTotals, captureTotal, findings, groupRows, reportCases, integration }: {
  environment: string;
  manualTotals: string;
  captureTotal: string;
  findings: string[];
  groupRows: { label: string; counts: Record<Outcome, number> }[];
  reportCases: ReportCase[];
  integration: string;
}) {
  return `<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>리서치 캔버스 LLM 회귀 평가</title>
<style>
  :root { font-family: system-ui, sans-serif; color: #163047; background: #f2f5f8; }
  body { width: min(100% - 2rem, 72rem); margin: 2rem auto; line-height: 1.55; overflow-wrap: anywhere; }
  h1, h2, h3, h4, p { margin-block: .6em; }
  section, article { margin-block: 1.25rem; padding: 1rem; background: #fff; border: 1px solid #d8e0e8; border-radius: .5rem; }
  a { color: #0754a6; }
  .table-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; }
  th, td { text-align: left; padding: .5rem .65rem; border-bottom: 1px solid #d8e0e8; }
  thead { background: #eef4fa; }
  .status { display: inline-block; padding: .05em .4em; border-radius: .25rem; font-weight: 650; background: #e5edf5; }
  .status.pass { background: #dff5e6; color: #14512b; }
  .status.partial { background: #fff1d5; color: #663900; }
  .status.fail, .status.blocked { background: #fbe5e5; color: #79292c; }
  figure { margin: 1rem 0; }
  img { display: block; max-width: 100%; height: auto; border: 1px solid #d8e0e8; }
  figcaption { margin-top: .25rem; }
  .case-id { color: #48617a; }
</style>
</head>
<body>
<main>
<h1>리서치 캔버스 LLM 회귀 평가</h1>
<p>${escapeHtml(environment)}</p>
<p><strong>${escapeHtml(manualTotals)}</strong></p>
<p>${escapeHtml(captureTotal)} · <a href="playwright-report/index.html">브라우저 실행 보고서</a> · <a href="REPORT.md">Markdown</a></p>
${findings.length ? `<ul>${findings.map(finding => `<li>${escapeHtml(finding.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replaceAll("**", ""))}</li>`).join("")}</ul>` : ""}
${integration}
<section aria-labelledby="group-title">
<h2 id="group-title">시작 질문 그룹</h2>
<div class="table-wrap"><table><thead><tr><th scope="col">그룹</th><th scope="col">PASS</th><th scope="col">PARTIAL</th><th scope="col">FAIL</th><th scope="col">BLOCKED</th><th scope="col">UNVERIFIED</th></tr></thead><tbody>
${groupRows.map(({ label, counts }) => `<tr><th scope="row">${escapeHtml(label)}</th>${Object.values(counts).map(count => `<td>${count}</td>`).join("")}</tr>`).join("\n")}
</tbody></table></div>
</section>
<section aria-labelledby="case-title">
<h2 id="case-title">문항별 품질 판정</h2>
<div class="table-wrap"><table><thead><tr><th scope="col">문항</th><th scope="col">판정</th><th scope="col">블록 수</th></tr></thead><tbody>
${reportCases.map(({ scenario, outcome, capture }) => `<tr><th scope="row"><a href="#${escapeHtml(scenario.id)}">${escapeHtml(scenario.id)}</a></th><td>${statusBadge(outcome)}</td><td>${capture?.data.blocks.length ?? "—"}</td></tr>`).join("\n")}
</tbody></table></div>
</section>
${reportCases.map(renderCaseHtml).join("\n")}
</main>
</body>
</html>
`;
}

function renderCaseHtml({ scenario, outcome, assessment, capture, criteria }: ReportCase) {
  const files = capture?.files ?? [];
  return `<article id="${escapeHtml(scenario.id)}">
<p class="case-id">${escapeHtml(scenario.id)} · ${statusBadge(outcome)}</p>
<h2>${escapeHtml(scenario.prompt)}</h2>
<p>${escapeHtml(assessment?.notes ?? "직접 평가 대기")}</p>
<div class="table-wrap"><table><thead><tr><th scope="col">평가 기준</th><th scope="col">판정</th></tr></thead><tbody>
${criteria.map(({ criterion, status }) => `<tr><th scope="row">${escapeHtml(criterion)}</th><td>${statusBadge(status)}</td></tr>`).join("\n")}
</tbody></table></div>
${files.length ? `<p>${files.map(({ label, relative }) => `<a href="${escapeHtml(relative)}">${escapeHtml(label)}</a>`).join(" · ")}</p>` : ""}
${files.filter(({ relative }) => relative.endsWith(".png")).map(({ label, relative }) =>
    `<figure><a href="${escapeHtml(relative)}"><img src="${escapeHtml(relative)}" alt="${escapeHtml(`${scenario.id} ${label}`)}" loading="lazy"></a><figcaption>${escapeHtml(label)}</figcaption></figure>`).join("\n")}
</article>`;
}

async function readEvidence(runDir: string) {
  const result = new Map<string, Capture>();
  const output = path.join(runDir, "cases");
  for (const dir of await readdir(output, { withFileTypes: true })) {
    if ((!dir.isDirectory() && !dir.isSymbolicLink()) || dir.name === "artifacts") continue;
    const relative = `cases/${encodeURIComponent(dir.name)}`;
    const data = await readFile(path.join(output, dir.name, "evidence.json"), "utf8")
      .then(contents => JSON.parse(contents) as Capture["data"])
      .catch((error: NodeJS.ErrnoException) => {
        if (error.code !== "ENOENT") throw error;
        return undefined;
      });
    if (!data) continue;
    if (result.has(data.id)) throw new Error(`More than one capture for ${data.id}; use separate run IDs.`);
    const files = [{ label: "내용", relative: `${relative}/evidence.json` }];
    for (const [name, label] of [
      ["canvas.png", "화면"], ["draft.json", "저장 결과"], ["interaction.json", "조작 기록"],
      ["interaction-before.png", "조작 전"], ["interaction-after.png", "조작 후"],
    ]) {
      const fileExists = await stat(path.join(output, dir.name, name)).then(file => file.isFile(), () => false);
      if (fileExists) files.push({ label, relative: `${relative}/${name}` });
    }
    result.set(data.id, { data, files });
  }
  return result;
}

function validateAssessment(scenario: Scenario, assessment: Assessment, capture: Capture | undefined) {
  const { shared, criteria, outcome, notes } = assessment;
  const checks = [...shared, ...criteria];
  if (!notes.trim() || shared.length !== commonCriteria.length || criteria.length !== scenario.criteria.length ||
      !checks.every(check => checkStatuses.includes(check)) || ![...checkStatuses, "BLOCKED"].includes(outcome)) {
    throw new Error(`Invalid assessment for ${scenario.id}`);
  }
  if (!capture && outcome !== "BLOCKED" && outcome !== "UNVERIFIED") {
    throw new Error(`Evidence missing for assessed case ${scenario.id}`);
  }
  if (outcome === "PASS" && checks.some(check => check !== "PASS")) {
    throw new Error(`All criteria must pass for ${scenario.id}`);
  }
  if (outcome === "PASS" && (!capture?.files.some(file => file.relative.endsWith("/canvas.png")) || capture.data.runnerError)) {
    throw new Error(`A complete capture and screenshot are required for ${scenario.id}`);
  }
}

void main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});

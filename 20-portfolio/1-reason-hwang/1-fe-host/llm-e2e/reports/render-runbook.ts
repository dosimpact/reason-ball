import { execFileSync } from "node:child_process";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { researchCanvasStarterGroups } from "../../src/_pages/research-canvas/model/starter-groups";
import { cases, commonCriteria } from "../test-assets/cases";
import { escapeHtml as escape, isRunId, readIntegrationSummary, renderIntegrationHtml, reviewCases, type Assessment, type Outcome, type Review } from "./review";

const reports = fileURLToPath(new URL("./", import.meta.url));
const runbook = fileURLToPath(new URL("../../../docs/human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html", import.meta.url));
const start = "        <!-- LLM regression report start -->";
const end = "        <!-- LLM regression report end -->";
const glyphs = { PASS: "✓", FAIL: "✕", PARTIAL: "◐", UNVERIFIED: "?", BLOCKED: "–" };
type Evidence = { id: string; input: string; folder: string; files: string[] };
type Scenario = typeof cases[number];

const descriptions: Record<string, string> = {
  "03": "전체 회귀 수정과 후속 재검증",
  "04": "3회차 실패 문항 재검증",
  "05": "Grafana 방식 그리드 · 생성·실조회·패널 조작 회귀",
  "06": "1·2열 그리드 템플릿과 자동 압축 · 전체 회귀",
};

function badge(status: Outcome) {
  if (!Object.hasOwn(glyphs, status)) throw new Error(`Invalid verdict: ${status}`);
  return `<span class="llm-verdict llm-${status.toLowerCase()}" data-verdict="${status}"><span aria-hidden="true">${glyphs[status]}</span> ${status}</span>`;
}

function rubric(criteria: readonly string[], statuses?: readonly Outcome[]) {
  if (statuses && statuses.length !== criteria.length) throw new Error("Rubric and verdict counts differ.");
  return `<ul class="llm-rubric"${statuses ? ' role="list"' : ""}>${criteria.map((text, i) => statuses
    ? `<li>${badge(statuses[i])}<span>${escape(text)}</span></li>`
    : `<li>${escape(text)}</li>`).join("")}</ul>`;
}

function readEvidence(runId: string) {
  if (!isRunId(runId)) throw new Error("Invalid review run ID.");
  const folder = path.join(reports, "runs", runId, "cases");
  const evidence = new Map<string, Evidence>();
  for (const entry of readdirSync(folder, { withFileTypes: true })) {
    if ((!entry.isDirectory() && !entry.isSymbolicLink()) || entry.name === "artifacts") continue;
    const caseFolder = path.join(folder, entry.name);
    const files = readdirSync(caseFolder);
    if (!files.includes("evidence.json")) continue;
    const { id, input } = JSON.parse(readFileSync(path.join(caseFolder, "evidence.json"), "utf8"));
    if (evidence.has(id)) throw new Error(`Duplicate evidence for ${runId}/${id}`);
    evidence.set(id, { id, input, folder: caseFolder, files });
  }
  return evidence;
}

function image(capture: Evidence, name: string, label: string) {
  const file = path.join(capture.folder, name);
  const png = readFileSync(file);
  const originalWidth = png.readUInt32BE(16);
  const originalHeight = png.readUInt32BE(20);
  const scale = Math.min(1, 1280 / originalWidth, 3200 / originalHeight);
  const width = Math.round(originalWidth * scale);
  const height = Math.round(originalHeight * scale);
  const webp = execFileSync("cwebp", ["-quiet", "-q", "77", "-resize", String(width), String(height), file, "-o", "-"], { maxBuffer: 8 * 1024 * 1024 });
  return `<figure><img alt="${label}" loading="lazy" decoding="async" width="${width}" height="${height}" data-capture="${name}" src="data:image/webp;base64,${webp.toString("base64")}"><figcaption>${label} · ${capture.id}</figcaption></figure>`;
}

function renderCase(scenario: Scenario, assessment?: Assessment, capture?: Evidence) {
  const summary = `<summary><span class="llm-question">${escape(scenario.prompt)}</span>${assessment ? badge(assessment.outcome) : ""}</summary>`;
  const checks = `<div class="llm-case-checks"><h5>문항 평가 기준</h5>${rubric(scenario.criteria, assessment?.criteria)}${assessment ? `<h5>공통 평가 기준</h5>${rubric(commonCriteria, assessment.shared)}<h5>판정 근거</h5><p>${escape(assessment.notes)}</p>` : ""}</div>`;
  let evidence = "";
  if (assessment && capture) {
    const figures = [image(capture, "canvas.png", "실제 Playwright 실행 화면")];
    for (const [filename, label] of [["interaction-before.png", "조작 전 화면"], ["interaction-after.png", "조작 후 화면"]]) {
      if (capture.files.includes(filename)) figures.push(image(capture, filename, label));
    }
    evidence = `<div class="llm-case-evidence">\n${figures.join("\n")}\n</div>`;
  }
  return `<details class="source-reference llm-case" data-test-case="${scenario.id}">
${summary}
<div class="llm-case-body${assessment ? " llm-case-report" : ""}">${checks}${evidence}</div>
</details>`;
}

function renderGroups(scenarios: Scenario[], render: (scenario: Scenario) => string) {
  return researchCanvasStarterGroups.flatMap(({ id, label }) => {
    const groupCases = scenarios.filter(scenario => scenario.groupId === id);
    if (!groupCases.length) return [];
    return [`<div class="llm-group" data-test-group="${id}">
<h4>${escape(label)} <span>${groupCases.length}문항</span></h4>
${groupCases.map(render).join("\n")}
</div>`];
  }).join("\n");
}

function renderLegacyGridE2E(round: Review) {
  if (round.runId !== "2026-12-03-round05-grafana") return "";
  const base = "../../../../1-fe-host/llm-e2e/reports/runs/2026-12-03-grid-acceptance";
  const original = JSON.parse(readFileSync(path.join(reports, "runs", "2026-12-03-grid-acceptance", "e2e-full.json"), "utf8"));
  const recheck = JSON.parse(readFileSync(path.join(reports, "runs", "2026-12-03-grid-acceptance", "e2e-oil-recheck.json"), "utf8"));
  if (original.stats.expected !== 43 || original.stats.unexpected !== 1 || original.stats.skipped !== 0
    || recheck.stats.expected !== 1 || recheck.stats.unexpected !== 0 || recheck.stats.skipped !== 0) {
    throw new Error("Grid E2E summary differs from the verified 43 + 1 recheck scope.");
  }
  return `<section class="llm-grid-e2e" id="research-canvas-grid-e2e" aria-labelledby="research-canvas-grid-e2e-title">
<h4 id="research-canvas-grid-e2e-title">그리드 통합 E2E · 44개 시나리오 최종 통과</h4>
<p>커밋 <code>7a95f395</code> · 실제 데이터 워크북 7개 포함 · SKIP 0. 전체 실행은 43 PASS·1 환경 중단이었고, 중단 문항 재실행은 1 PASS였다. 두 실행을 합쳐 44개 시나리오의 최종 통과를 확인했다.</p>
<div class="table-wrap"><table><thead><tr><th>검증</th><th>결과</th><th>범위</th></tr></thead><tbody>
<tr><td>전체 Chromium E2E</td><td>43 PASS · 1 환경 중단</td><td>선택·Ctrl/⌘·Shift, 이동·리사이징·핀, 출처, 전체화면, 저장·복원 및 라이브 워크북</td></tr>
<tr><td>석유 워크북 재실행</td><td>1 PASS · 33.2초</td><td>소스 고정 후 새 브라우저에서 재실행</td></tr>
<tr><td>단위 테스트 / Storybook</td><td>40 PASS / 7 PASS</td><td>충돌·독립 좌표·2열 배치·키보드 포커스 및 동적 차트 값 복구</td></tr>
<tr><td>빌드 / 타입 / FSD / 변경 파일 lint</td><td>PASS</td><td>전체 lint에는 이전 로컬 실행 CJS와 기존 검사 스크립트의 오류가 남음</td></tr>
</tbody></table></div>
<p>최초 석유 문항은 빈 작업본 저장 직후 개발 서버 Fast Refresh로 실행 요청이 시작되기 전에 중단됐다. 해당 실패를 삭제하지 않고 재실행 기록과 함께 보존했다. LLM 내용 품질 평가는 아래 선정 5문항의 별도 판정이며, E2E 44개 전체에 대한 수동 내용 평가를 뜻하지 않는다.</p>
<p><a href="${base}/VALIDATION.md">통합 검증 기록</a> · <a href="${base}/e2e-full-report/index.html">최초 E2E 실행 보고서</a> · <a href="${base}/oil-recheck-report/index.html">석유 문항 재실행 보고서</a></p>
<p>상세 실행 기록은 저장소 내 로컬 산출물이다. 검증용 스레드·Chromium·Host·FastAPI·격리 MCP와 임시 빌드 자원을 정리하고 전용 포트 해제를 확인했다.</p>
</section>`;
}

function renderRound(number: string, round: Review, latest: boolean) {
  const id = `llm-regression-round-${number}`;
  // Earlier rounds are historical evidence and may include reviewed, hand-edited text.
  // Update the newest round while retaining published older panes verbatim.
  if (!latest) {
    const previous = html.match(new RegExp(`<article class="llm-report-pane" id="${id}"[\\s\\S]*?</article>`));
    if (previous) return previous[0].replace('<span id="llm-regression-latest-evidence"></span>', "");
  }
  const evidence = readEvidence(round.runId);
  const integration = readIntegrationSummary(path.join(reports, "runs"), round.integrationRunId);
  const integrationHtml = integration
    ? renderIntegrationHtml(integration, `../../../../1-fe-host/llm-e2e/reports/runs/${round.integrationRunId}`, `${id}-integration-title`)
    : renderLegacyGridE2E(round);
  const scenarios = reviewCases(round);
  const counts = new Map<Outcome, number>();
  const groups = renderGroups(scenarios, scenario => {
    const assessment = round.assessments[scenario.id];
    const capture = evidence.get(scenario.id);
    if (!assessment || !capture?.files.includes("canvas.png") || capture.input !== scenario.prompt) {
      throw new Error(`Missing assessment or matching capture for ${round.runId}/${scenario.id}`);
    }
    counts.set(assessment.outcome, (counts.get(assessment.outcome) ?? 0) + 1);
    return renderCase(scenario, assessment, capture);
  });
  const totals = (Object.keys(glyphs) as Outcome[]).filter(status => counts.has(status))
    .map(status => `${badge(status)} <strong>${counts.get(status)}</strong>`).join(" · ");
  const findings = round.findings.map(finding => `<li>${escape(finding.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replaceAll("**", ""))}</li>`).join("\n");
  const title = `${Number(number)}회차 리포트 · ${descriptions[number] ?? round.runId}${round.caseIds ? ` · ${scenarios.length}문항` : ""}`;
  return `<article class="llm-report-pane" id="${id}" aria-labelledby="${id}-title">
<h3 id="${id}-title">${escape(title)}</h3>
${latest ? '<span id="llm-regression-latest-evidence"></span>' : ""}
<p class="llm-round-totals">${totals}</p>
<details class="source-reference llm-round-notes"><summary>실행 환경과 주요 결과</summary>
<div class="llm-case-body"><p>${escape(round.environment)}</p><ul>${findings}</ul></div></details>
${integrationHtml}
${groups}
</article>`;
}

const rounds = readdirSync(path.join(reports, "rounds")).flatMap(filename => {
  const match = /^(\d+)-.+\.json$/.exec(filename);
  if (!match) return [];
  const round = JSON.parse(readFileSync(path.join(reports, "rounds", filename), "utf8")) as Review;
  return [{ number: match[1], round }];
}).sort((first, second) => Number(first.number) - Number(second.number));
if (new Set(rounds.map(({ number }) => Number(number))).size !== rounds.length) throw new Error("Duplicate round number.");
if (!rounds.length) throw new Error("No published rounds found.");
const html = readFileSync(runbook, "utf8");
const startIndex = html.indexOf(start);
const endIndex = html.indexOf(end, startIndex + start.length);
if (startIndex < 0 || endIndex < 0) throw new Error("Runbook report markers are missing.");
const section = [
  start,
  '<nav class="llm-regression-subnav" aria-label="LLM 회귀 보기">',
  '<a href="#llm-regression-assets">테스트 자산</a>',
  ...rounds.map(({ number }) => `<a href="#llm-regression-round-${number}">${Number(number)}회차 리포트</a>`),
  '</nav>',
  '<div id="llm-regression-assets" aria-labelledby="llm-regression-assets-title">',
  `<h3 id="llm-regression-assets-title">테스트 자산 · ${cases.length}문항</h3>`,
  `<details class="source-reference llm-common"><summary>공통 평가 기준</summary><div class="llm-case-body">${rubric(commonCriteria)}</div></details>`,
  renderGroups(cases, scenario => renderCase(scenario)),
  '</div>',
  '<div id="llm-regression-reports">',
  ...rounds.map(({ number, round }, index) => renderRound(number, round, index === rounds.length - 1)),
  '</div>',
  end,
].join("\n");
writeFileSync(runbook, html.slice(0, startIndex) + section + html.slice(endIndex + end.length));

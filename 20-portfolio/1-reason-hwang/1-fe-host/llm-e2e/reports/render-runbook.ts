import { execFileSync } from "node:child_process";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { researchCanvasStarterGroups } from "../../src/_pages/research-canvas/model/starter-groups";
import { cases, commonCriteria } from "../test-assets/cases";

const reports = fileURLToPath(new URL("./", import.meta.url));
const runbook = fileURLToPath(new URL("../../../docs/human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html", import.meta.url));
const start = "        <!-- LLM regression report start -->";
const end = "        <!-- LLM regression report end -->";
const glyphs = { PASS: "✓", FAIL: "✕", PARTIAL: "◐", UNVERIFIED: "?", BLOCKED: "–" };
type Status = keyof typeof glyphs;
type Assessment = { shared: Status[]; criteria: Status[]; outcome: Status; notes: string };
type Round = { runId: string; environment: string; findings: string[]; assessments: Record<string, Assessment> };
type Evidence = { id: string; input: string; folder: string; files: string[] };
type Scenario = typeof cases[number];

const descriptions: Record<string, string> = {
  "01": "최초 33문항 평가",
  "02": "기업 소개·분기 매출 개선 후 평가",
  "03": "전체 회귀 수정과 후속 재검증",
};
const legacyAnchors: Record<string, string[]> = {
  "01": ["baseline"],
  "02": ["after-evidence", "comparison"],
  "03": ["latest-evidence"],
};

function escape(text: string) {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}

function badge(status: Status) {
  if (!Object.hasOwn(glyphs, status)) throw new Error(`Invalid verdict: ${status}`);
  return `<span class="llm-verdict llm-${status.toLowerCase()}" data-verdict="${status}"><span aria-hidden="true">${glyphs[status]}</span> ${status}</span>`;
}

function rubric(criteria: readonly string[], statuses?: readonly Status[]) {
  if (statuses && statuses.length !== criteria.length) throw new Error("Rubric and verdict counts differ.");
  return `<ul class="llm-rubric"${statuses ? ' role="list"' : ""}>${criteria.map((text, i) => statuses
    ? `<li>${badge(statuses[i])}<span>${escape(text)}</span></li>`
    : `<li>${escape(text)}</li>`).join("")}</ul>`;
}

function readEvidence(runId: string) {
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

function renderGroups(render: (scenario: Scenario) => string) {
  return researchCanvasStarterGroups.map(({ id, label }) => {
    const groupCases = cases.filter(scenario => scenario.groupId === id);
    return `<div class="llm-group" data-test-group="${id}">
<h4>${escape(label)} <span>${groupCases.length}문항</span></h4>
${groupCases.map(render).join("\n")}
</div>`;
  }).join("\n");
}

function renderRound(number: string, round: Round) {
  const id = `llm-regression-round-${number}`;
  const evidence = readEvidence(round.runId);
  const counts = new Map<Status, number>();
  const groups = renderGroups(scenario => {
    const assessment = round.assessments[scenario.id];
    const capture = evidence.get(scenario.id);
    if (!assessment || !capture?.files.includes("canvas.png") || capture.input !== scenario.prompt) {
      throw new Error(`Missing assessment or matching capture for ${round.runId}/${scenario.id}`);
    }
    counts.set(assessment.outcome, (counts.get(assessment.outcome) ?? 0) + 1);
    return renderCase(scenario, assessment, capture);
  });
  const totals = (Object.keys(glyphs) as Status[]).filter(status => counts.has(status))
    .map(status => `${badge(status)} <strong>${counts.get(status)}</strong>`).join(" · ");
  const findings = round.findings.map(finding => `<li>${escape(finding.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replaceAll("**", ""))}</li>`).join("\n");
  const title = `${Number(number)}회차 리포트 · ${descriptions[number] ?? round.runId}`;
  return `<article class="llm-report-pane" id="${id}" aria-labelledby="${id}-title">
<h3 id="${id}-title">${escape(title)}</h3>
${(legacyAnchors[number] ?? []).map(anchor => `<span id="llm-regression-${anchor}"></span>`).join("")}
<p class="llm-round-totals">${totals}</p>
<details class="source-reference llm-round-notes"><summary>실행 환경과 주요 결과</summary>
<div class="llm-case-body"><p>${escape(round.environment)}</p><ul>${findings}</ul></div></details>
${groups}
</article>`;
}

const rounds = readdirSync(path.join(reports, "rounds")).flatMap(filename => {
  const match = /^(\d+)-.+\.json$/.exec(filename);
  if (!match) return [];
  const round = JSON.parse(readFileSync(path.join(reports, "rounds", filename), "utf8")) as Round;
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
  renderGroups(scenario => renderCase(scenario)),
  '</div>',
  '<div id="llm-regression-reports">',
  ...rounds.map(({ number, round }) => renderRound(number, round)),
  '</div>',
  end,
].join("\n");
writeFileSync(runbook, html.slice(0, startIndex) + section + html.slice(endIndex + end.length));

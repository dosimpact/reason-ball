import { readFileSync, realpathSync, statSync } from "node:fs";
import path from "node:path";
import { cases } from "../test-assets/cases";

export const checkStatuses = ["PASS", "PARTIAL", "FAIL", "UNVERIFIED"] as const;
export type Check = typeof checkStatuses[number];
export type Outcome = Check | "BLOCKED";
export type Assessment = { shared: Check[]; criteria: Check[]; outcome: Outcome; notes: string };
export type Review = {
  runId: string;
  environment: string;
  findings: string[];
  caseIds?: string[];
  integrationRunId?: string;
  assessments: Record<string, Assessment>;
};

export function reviewCases({ caseIds, assessments }: Review) {
  const ids = new Set(caseIds ?? cases.map(scenario => scenario.id));
  const scenarios = cases.filter(scenario => ids.has(scenario.id));
  if (!scenarios.length || ids.size !== scenarios.length || (caseIds && caseIds.length !== ids.size)) {
    throw new Error("The review scope contains unknown or duplicate case IDs, or is empty.");
  }
  for (const id of Object.keys(assessments)) {
    if (!ids.has(id)) throw new Error(`Assessment outside the review scope: ${id}`);
  }
  return scenarios;
}

export type IntegrationSummary = {
  title: string;
  sourceCommit: string;
  checks: { name: string; result: string; scope: string }[];
  findings: string[];
  links: { label: string; path: string }[];
};

export function isRunId(value: unknown): value is string {
  return typeof value === "string" && /^[a-zA-Z0-9][a-zA-Z0-9_-]*$/.test(value);
}

export function escapeHtml(text: string) {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}

export function readIntegrationSummary(runsDirectory: string, runId: Review["integrationRunId"]): IntegrationSummary | undefined {
  if (runId === undefined) return undefined;
  if (!isRunId(runId)) throw new Error("Invalid integrationRunId.");
  const runsRoot = realpathSync(runsDirectory);
  const summaryRoot = realpathSync(path.join(runsRoot, runId));
  if (path.dirname(summaryRoot) !== runsRoot) throw new Error(`Integration run directory outside reports/runs: ${runId}`);

  const checkedFile = (file: string) => {
    const parts = file.split("/");
    if (parts.some(part => !part || part === "." || part === ".." || part.includes("\\") || part.includes(":")
      || [...part].some(character => character.charCodeAt(0) < 32))) {
      throw new Error(`Invalid integration artifact path: ${file}`);
    }
    const resolved = realpathSync(path.join(summaryRoot, ...parts));
    if (!resolved.startsWith(summaryRoot + path.sep) || !statSync(resolved).isFile()) {
      throw new Error(`Integration artifact must be a file within the integration run: ${file}`);
    }
    return resolved;
  };
  const summary = JSON.parse(readFileSync(checkedFile("summary.json"), "utf8")) as IntegrationSummary | null;
  const hasText = (value: unknown): value is string => typeof value === "string" && value.trim().length > 0;
  if (!summary || !hasText(summary.title) || !hasText(summary.sourceCommit)
    || !Array.isArray(summary.checks) || summary.checks.length === 0
    || !summary.checks.every(check => check && hasText(check.name) && hasText(check.result) && hasText(check.scope))
    || !Array.isArray(summary.findings) || !summary.findings.every(hasText)
    || !Array.isArray(summary.links) || !summary.links.every(link => link && hasText(link.label) && hasText(link.path))) {
    throw new Error(`Invalid integration summary: ${runId}/summary.json`);
  }
  for (const link of summary.links) checkedFile(link.path);
  return summary;
}

export function integrationLink(base: string, relativePath: string) {
  const encodedPath = relativePath.split("/").map(part =>
    encodeURIComponent(part).replace(/[!'()*]/g, character => `%${character.charCodeAt(0).toString(16)}`)).join("/");
  return `${base}/${encodedPath}`;
}

export function renderIntegrationHtml(summary: IntegrationSummary, base: string, titleId: string) {
  return `<section class="llm-grid-e2e" aria-labelledby="${titleId}">
<h4 id="${titleId}">${escapeHtml(summary.title)}</h4>
<p>소스 커밋 <code>${escapeHtml(summary.sourceCommit)}</code></p>
<p>아래는 통합 동작 검증 결과입니다. LLM 문항의 내용 품질은 별도로 직접 평가했습니다.</p>
<div class="table-wrap"><table><thead><tr><th scope="col">검증</th><th scope="col">결과</th><th scope="col">범위</th></tr></thead><tbody>
${summary.checks.map(({ name, result, scope }) => `<tr><th scope="row">${escapeHtml(name)}</th><td>${escapeHtml(result)}</td><td>${escapeHtml(scope)}</td></tr>`).join("\n")}
</tbody></table></div>
${summary.findings.length ? `<ul>${summary.findings.map(finding => `<li>${escapeHtml(finding)}</li>`).join("")}</ul>` : ""}
${summary.links.length ? `<p>${summary.links.map(({ label, path: file }) => `<a href="${escapeHtml(integrationLink(base, file))}">${escapeHtml(label)}</a>`).join(" · ")}</p>` : ""}
</section>`;
}

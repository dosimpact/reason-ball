import { readFile, readdir, stat, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { cases, commonCriteria } from "../test-assets/cases";
import { researchCanvasStarterGroups } from "../../src/_pages/research-canvas/model/starter-groups";

const statuses = ["PASS", "PARTIAL", "FAIL", "UNVERIFIED"] as const;
type Check = typeof statuses[number];
type Outcome = Check | "BLOCKED";
type Assessment = { shared: Check[]; criteria: Check[]; outcome: Outcome; notes: string };
type Review = { runId: string; environment: string; findings: string[]; assessments: Record<string, Assessment> };
type Capture = {
  data: { id: string; input: string; blocks: unknown[]; runnerError?: string };
  files: { label: string; relative: string }[];
};

async function main() {
  const [, , runId, reviewFile] = process.argv;
  if (!runId || !/^[a-zA-Z0-9][a-zA-Z0-9_-]*$/.test(runId)) {
    throw new Error("Usage: pnpm exec tsx llm-e2e/reports/render-report.ts RUN_ID [review.json]");
  }
  const runDir = path.join(fileURLToPath(new URL("./runs/", import.meta.url)), runId);
  const review = JSON.parse(await readFile(reviewFile ?? path.join(runDir, "review.json"), "utf8")) as Review;
  if (review.runId !== runId) throw new Error("Review must identify the same run as the evidence.");
  const evidence = await readEvidence(runDir);
  const expectedIds = new Set(cases.map(scenario => scenario.id));
  for (const id of Object.keys(review.assessments)) {
    if (!expectedIds.has(id)) throw new Error(`Unrecognized case ${id}`);
  }

  const totals = { PASS: 0, PARTIAL: 0, FAIL: 0, BLOCKED: 0, UNVERIFIED: 0 };
  const byGroup = new Map<string, { label: string; counts: Record<Outcome, number> }>(
    researchCanvasStarterGroups.map(({ id, label }) => [id, { label, counts: { ...totals } }]),
  );
  const summary: string[] = [];
  const detail: string[] = [];
  for (const scenario of cases) {
    const assessment = review.assessments[scenario.id];
    const capture = evidence.get(scenario.id);
    if (capture?.data.input !== undefined && capture.data.input !== scenario.prompt) {
      throw new Error(`Captured prompt changed for ${scenario.id}`);
    }
    if (assessment) validateAssessment(scenario, assessment, capture);
    const outcome = assessment?.outcome ?? "UNVERIFIED";
    totals[outcome]++;
    byGroup.get(scenario.groupId)!.counts[outcome]++;
    const files = (capture?.files ?? []).map(file => `[${file.label}](${file.relative})`).join(" · ");
    summary.push(`| [${scenario.id}](#${scenario.id}) | ${outcome} | ${capture?.data.blocks.length ?? "—"} | ${files || "—"} |`);
    detail.push(
      `## ${scenario.id}`, "", `> ${scenario.prompt}`, "",
      `**${outcome}** ${assessment?.notes ?? "직접 평가 대기"}`, "",
      "| 평가 기준 | 판정 |", "| --- | --- |",
      ...commonCriteria.map((criterion, i) => `| ${criterion} | ${assessment?.shared[i] ?? "UNVERIFIED"} |`),
      ...scenario.criteria.map((criterion, i) => `| ${criterion} | ${assessment?.criteria[i] ?? "UNVERIFIED"} |`),
      "",
    );
  }
  const body = [
    "# 리서치 캔버스 LLM 회귀 평가", "",
    review.environment, "",
    `수동 판정 ${Object.entries(totals).map(([label, count]) => `${label} ${count}`).join(" · ")}`,
    `Playwright가 수집한 문항 ${evidence.size}/${cases.length} · [브라우저 실행 보고서](playwright-report/index.html)`, "",
    ...review.findings.map(finding => `- ${finding}`), "",
    "| 시작 질문 그룹 | PASS | PARTIAL | FAIL | BLOCKED | UNVERIFIED |", "| --- | ---: | ---: | ---: | ---: | ---: |",
    ...[...byGroup.values()].map(({ label, counts }) => `| ${label} | ${Object.values(counts).join(" | ")} |`), "",
    "| 문항 | 품질 판정 | 블록 수 | 증거 |", "| --- | --- | ---: | --- |",
    ...summary, "", ...detail,
  ].join("\n");
  const report = path.join(runDir, "REPORT.md");
  await writeFile(report, body);
  console.log(report);
  if (totals.PASS !== cases.length) process.exitCode = 1;
}

async function readEvidence(runDir: string) {
  const result = new Map<string, Capture>();
  const output = path.join(runDir, "cases");
  for (const dir of await readdir(output, { withFileTypes: true })) {
    if (!dir.isDirectory() || dir.name === "artifacts") continue;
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

function validateAssessment(scenario: typeof cases[number], assessment: Assessment, capture: Capture | undefined) {
  const { shared, criteria, outcome, notes } = assessment;
  const checks = [...shared, ...criteria];
  if (!notes.trim() || shared.length !== commonCriteria.length || criteria.length !== scenario.criteria.length ||
      !checks.every(check => statuses.includes(check)) || ![...statuses, "BLOCKED"].includes(outcome)) {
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

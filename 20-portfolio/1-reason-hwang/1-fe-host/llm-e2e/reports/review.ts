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

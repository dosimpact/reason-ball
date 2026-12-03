import { readFileSync } from "node:fs";
import path from "node:path";
import { researchCanvasStarterGroups } from "../../src/_pages/research-canvas/model/starter-groups";

const sections = readFileSync(path.join(__dirname, "cases.md"), "utf8").split(/^## /m).slice(1);
const assets = new Map<string, { prompt?: string; criteria: string[] }>();

for (const section of sections) {
  const [id, ...lines] = section.trimEnd().split(/\r?\n/);
  const content = lines.filter(line => line.trim() !== "");
  const prompt = content[0]?.startsWith("> ") ? content.shift()?.slice(2) : undefined;
  if (assets.has(id) || !content.length || content.some(line => !line.startsWith("- ") || !line.slice(2).trim())) {
    throw new Error(`Invalid regression asset "${id}" in test-assets/cases.md.`);
  }
  assets.set(id, { prompt, criteria: content.map(line => line.slice(2)) });
}

const shared = assets.get("공통 평가 기준");
if (!shared || shared.prompt !== undefined) {
  throw new Error("Add the shared evaluation criteria to test-assets/cases.md.");
}
export const commonCriteria: readonly string[] = shared.criteria;
assets.delete("공통 평가 기준");

export const cases = researchCanvasStarterGroups.flatMap(group =>
  group.questions.map((prompt, index) => {
    const id = `${group.id}-${String(index + 1).padStart(2, "0")}`;
    const asset = assets.get(id);
    if (asset?.prompt !== prompt) {
      throw new Error(`Update the input and verify its rubric for "${id}" in test-assets/cases.md.`);
    }
    assets.delete(id);
    return { id, groupId: group.id, prompt: asset.prompt, criteria: asset.criteria };
  })
);

if (assets.size) {
  throw new Error(`Unused regression assets in test-assets/cases.md: ${[...assets.keys()].join(", ")}.`);
}

import { randomUUID } from "node:crypto";
import { expect, type Page } from "@playwright/test";
import { processResearchCanvasDraft } from "../../../src/_pages/research-canvas/model/draft-validation";
import type { CanvasPatch } from "../../../src/_pages/research-canvas/api/research-canvas";
import type { ResearchCanvas } from "../../../src/_pages/research-canvas/model/research-canvas";
import { canonicalCanvasSnapshot } from "../../../src/_pages/research-canvas/model/canvas-program";

export type DraftRunInput = {
  question: string;
  turnId: string;
  expectedRevision: number;
  selectedIds?: string[];
};

type Turn = ResearchCanvas["conversation"][number];
type Stored = { document: ResearchCanvas; revision: number };

export async function openSavedCanvas(page: Page, id: string) {
  const picker = page.getByRole("combobox", { name: "저장된 캔버스" });
  await picker.selectOption(id);
}

export async function reloadAndOpenSavedCanvas(page: Page) {
  const id = new URL(page.url()).searchParams.get("id");
  expect(id).toBeTruthy();
  await page.reload();
  await openSavedCanvas(page, id!);
}

export async function mockCanvasDrafts(page: Page, { firstThreadId = randomUUID(), initial }: {
  firstThreadId?: string;
  initial?: ResearchCanvas;
} = {}) {
  const drafts = new Map<string, Stored>();
  function seed(document: ResearchCanvas) {
    const threadId = document.threadId ?? randomUUID();
    drafts.set(threadId, { document: { ...document, threadId }, revision: 1 });
  }
  if (initial) seed(initial);
  await page.route("**/api/research-canvas/threads", route => route.fulfill({
    json: { items: Array.from(drafts.values(), ({ document: { id, title, threadId } }) => ({ id, title, threadId })) },
  }));
  await page.route("**/api/fastapi-langgraph/threads/*", route => route.fulfill({ json: { status: "idle" } }));
  const reads: string[] = [];
  const writes: { expectedRevision: number; changes: Partial<ResearchCanvas> }[] = [];
  let threadCreations = 0;

  await page.route("**/api/fastapi-langgraph/threads", async route => {
    if (route.request().method() !== "POST") return route.fallback();
    const thread_id = threadCreations++ === 0 ? firstThreadId : randomUUID();
    return route.fulfill({ json: { thread_id } });
  });
  await page.route("**/api/fastapi-langgraph/research-canvas/drafts/*", async route => {
    const threadId = new URL(route.request().url()).pathname.split("/").at(-1)!;
    const previous = drafts.get(threadId);
    if (route.request().method() === "GET") {
      reads.push(threadId);
      return previous ? route.fulfill({ json: previous })
        : route.fulfill({ status: 404, json: { detail: "Research Canvas draft not found" } });
    }
    const write = route.request().postDataJSON() as typeof writes[number];
    writes.push(write);
    if (write.expectedRevision !== (previous?.revision ?? 0)) {
      return route.fulfill({ status: 409, json: { detail: "Research Canvas draft changed" } });
    }
    const current = previous && canonicalCanvasSnapshot(previous.document);
    const candidate = { ...current, ...write.changes, threadId };
    for (const key of ["program", "state", "queryData"] as const) {
      if (candidate[key] === null) delete candidate[key];
    }
    const draft = {
      document: processResearchCanvasDraft({ mode: "validate", document: candidate }),
      revision: write.expectedRevision + 1,
    };
    drafts.set(threadId, draft);
    return route.fulfill({ json: draft });
  });

  function commit(threadId: string, input: DraftRunInput, answer: string, options: {
    patches?: CanvasPatch[];
    inlineChatProgram?: string;
    activities?: Turn["activities"];
  } = {}) {
    const draft = drafts.get(threadId);
    if (!draft || draft.revision !== input.expectedRevision) throw new Error("Unexpected draft revision in managed run");
    const { patches = [], ...details } = options;
    const selectedIds = input.selectedIds ?? [];
    const selectedBlocks = draft.document.blocks.filter(block => selectedIds.includes(block.id)).map(({ id, title }) => ({ id, title }));
    const document = processResearchCanvasDraft({
      mode: "commit", document: draft.document, patches, selectedIds,
      turn: { id: input.turnId, question: input.question, status: "complete", answer, selectedBlocks, ...details },
    });
    drafts.set(threadId, { document, revision: draft.revision + 1 });
  }

  return { drafts, reads, writes, commit, seed, threadCreations: () => threadCreations };
}

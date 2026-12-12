import { describe, expect, it } from "vitest";
import { canvasSummary, rememberCanvas } from "./storage";

describe("server canvas index", () => {
  const summary = { id: "canvas", threadId: "thread", title: "기존 제목" };
  const draft = { ...summary, title: "수정된 제목", blocks: [], conversation: [] };
  it("keeps only summaries and moves a saved thread to the front", () => {
    const other = { ...summary, threadId: "other" };
    expect(rememberCanvas([other, summary], draft)).toEqual([{ ...summary, title: draft.title }, other]);
  });
  it("excludes an unsaved draft without a server thread", () => {
    expect(rememberCanvas([], { ...draft, threadId: undefined })).toEqual([]);
    expect(canvasSummary.safeParse({ ...draft, threadId: undefined }).success).toBe(false);
  });
});

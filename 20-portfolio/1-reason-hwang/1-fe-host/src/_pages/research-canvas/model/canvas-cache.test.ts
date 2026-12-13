import { describe, expect, it } from "vitest";
import { canvasSummary, rememberCanvas } from "./storage";

describe("server canvas index", () => {
  const summary = { id: "canvas", threadId: "thread", title: "기존 제목" };
  const draft = { ...summary, title: "수정된 제목", blocks: [], conversation: [] };
  const other = { ...summary, threadId: "other" };
  it("keeps the original position on read or rename, even outside loaded pages", () => {
    const items = [other, summary];
    expect(rememberCanvas(items, { ...draft, title: summary.title })).toBe(items);
    expect(rememberCanvas(items, draft)).toEqual([other, { ...summary, title: draft.title }]);
    expect(rememberCanvas([other], draft)).toEqual([other]);
  });
  it("moves a newly created or continued conversation to the front once", () => {
    expect(rememberCanvas([other], draft, true)).toEqual([{ ...summary, title: draft.title }, other]);
    expect(rememberCanvas([other, summary], draft, true)).toEqual([{ ...summary, title: draft.title }, other]);
  });
  it("excludes an unsaved draft without a server thread", () => {
    expect(rememberCanvas([], { ...draft, threadId: undefined })).toEqual([]);
    expect(canvasSummary.safeParse({ ...draft, threadId: undefined }).success).toBe(false);
  });
});

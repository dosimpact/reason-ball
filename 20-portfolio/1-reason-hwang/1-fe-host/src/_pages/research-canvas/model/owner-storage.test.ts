import { afterEach, expect, it, vi } from "vitest";
import { readOwners, writeOwner } from "./storage";

const listing = { topic: "", listed: true, imports: 0, updatedAt: "2026-12-01" };
function owner(id: string) {
  return { ...listing, id, title: id, ownerToken: id + "-token" };
}

afterEach(() => vi.unstubAllGlobals());

it.each(["analysis-desk-owners-v1", "research-canvas-owners-v1"])("keeps independent publications and revocations over %s", key => {
  const values = new Map([[key, JSON.stringify([owner("old")])]]);
  vi.stubGlobal("localStorage", {
    get length() { return values.size; },
    key: (index: number) => [...values.keys()][index] ?? null,
    getItem: (name: string) => values.get(name) ?? null,
    removeItem: (name: string) => values.delete(name),
    setItem: (name: string, raw: string) => values.set(name, raw),
  });

  writeOwner("a", owner("a"));
  writeOwner("b", owner("b"));
  writeOwner("old", { ...owner("old"), title: "updated" });
  expect(readOwners()).toEqual(expect.arrayContaining([owner("a"), owner("b"), { ...owner("old"), title: "updated" }]));
  writeOwner("old", null);
  writeOwner("old", { ...owner("old"), title: "late edit" });
  writeOwner("b", { ...owner("b"), topic: "new topic" });
  expect(readOwners().sort((a, b) => a.id.localeCompare(b.id))).toEqual([owner("a"), { ...owner("b"), topic: "new topic" }]);
});

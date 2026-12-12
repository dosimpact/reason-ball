import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import process from "node:process";
import { DatabaseSync } from "node:sqlite";
import test from "node:test";
import { require as load } from "tsx/cjs/api";

test("existing live links remain readable after adding listing metadata", t => {
  const folder = mkdtempSync(join(tmpdir(), "canvas-links-"));
  t.after(() => rmSync(folder, { recursive: true, force: true }));
  const path = join(folder, "shares.sqlite");
  process.env.RESEARCH_CANVAS_SHARES_DB = path;
  const legacy = new DatabaseSync(path);
  legacy.exec(`CREATE TABLE research_canvas_live_shares (
    threadId TEXT PRIMARY KEY, id TEXT NOT NULL UNIQUE, listed INTEGER NOT NULL,
    topic TEXT NOT NULL, updatedAt TEXT NOT NULL);
    INSERT INTO research_canvas_live_shares VALUES ('t', 'link', 1, '', '2026-12-01');`);
  legacy.close();
  const { browse, findLiveShare, refreshLiveListing } = load(
    "../src/_app/api/research-canvas-shares/store.ts", import.meta.url,
  );
  assert.equal(findLiveShare("id", "link").threadId, "t");
  refreshLiveListing("link", { title: "Recovered", kinds: ["price"], revision: 0 });
  assert.equal(browse("", "", false, "price")[0].title, "Recovered");
});

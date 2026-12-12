import assert from "node:assert/strict";
import process from "node:process";
import test from "node:test";
import { require as load } from "tsx/cjs/api";

test("fixed publications use session ownership while public readers see only published fields", () => {
  process.env.RESEARCH_CANVAS_SHARES_DB = ":memory:";
  const { publish, publicationsByOwner, manage, view, browse } = load(
    "../src/_app/api/research-canvas-shares/store.ts", import.meta.url,
  );
  const { id } = publish("first", "Private link", "", false, { blocks: [] });
  assert.deepEqual(publicationsByOwner("second"), []);
  assert.deepEqual(publicationsByOwner("first").map(row => row.id), [id]);
  assert.equal(manage(id, "second", { listed: true }), 0);
  assert.equal(manage(id, "second"), 0);
  assert.deepEqual(browse("", "", false, ""), []);
  assert.equal(view(id).title, "Private link");
  assert.equal(manage(id, "first", { listed: true }), 1);
  const [listing] = browse("", "", false, "");
  assert.equal(listing.id, id);
  for (const row of [view(id), listing, publicationsByOwner("first")[0]]) {
    assert.equal("owner" in row || "ownerToken" in row, false);
  }
  assert.equal(manage(id, "first"), 1);
  assert.equal(view(id), null);
});

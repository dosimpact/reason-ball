import { test } from "node:test";
import assert from "node:assert/strict";
import { PHASE_DEVELOPMENT_SERVER, PHASE_PRODUCTION_BUILD, PHASE_PRODUCTION_SERVER } from "next/constants.js";
import { nextOutputDirectory } from "../scripts/next-output-dir.mjs";

test("production build and start share an output separate from the live dev server", () => {
  const development = nextOutputDirectory(PHASE_DEVELOPMENT_SERVER);
  const build = nextOutputDirectory(PHASE_PRODUCTION_BUILD);
  const production = nextOutputDirectory(PHASE_PRODUCTION_SERVER);
  assert.equal(development, ".next");
  assert.equal(build, ".next-production");
  assert.equal(production, build);
  assert.notEqual(build, development);
});

test("owned validation servers can explicitly select their output in every phase", () => {
  for (const phase of [PHASE_DEVELOPMENT_SERVER, PHASE_PRODUCTION_BUILD, PHASE_PRODUCTION_SERVER]) {
    assert.equal(nextOutputDirectory(phase, ".next-isolated-check"), ".next-isolated-check");
  }
});

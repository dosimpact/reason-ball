import assert from "node:assert/strict";
import test from "node:test";
import { unstable_doesMiddlewareMatch } from "next/experimental/testing/server";
import { config } from "../middleware";
import { localDevToolsEnabled } from "../src/shared/config/local-dev-tools";

test("development tools follow the FE server mode", () => {
  assert.equal(localDevToolsEnabled("development"), true);
  assert.equal(localDevToolsEnabled("production"), false);
  assert.equal(localDevToolsEnabled("test"), false);
});

test("the Host guards the development pages and keeps canvas and share entry points available", () => {
  const matches = (url: string) => unstable_doesMiddlewareMatch({ config, url });
  for (const path of [
    "/research-canvas", "/api/research-canvas/shares", "/sec-collector", "/sec-modeling", "/sec-viewer?cik=1", "/dart-collector",
    "/chat", "/deep-agent-chat", "/langgraph-dev-chat", "/fastapi-chat",
    "/open-ui", "/open-ui/catalog", "/open-ui/gallery", "/remotes/template", "/remotes/todo",
  ]) assert.equal(matches(path), true, path);
  for (const path of ["/", "/desk", "/research-canvas/share/example"]) {
    assert.equal(matches(path), false, path);
  }
});

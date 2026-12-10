import assert from "node:assert/strict";
import test from "node:test";
import { unstable_doesMiddlewareMatch } from "next/experimental/testing/server";
import { config } from "../middleware";
import { localDevToolsEnabled } from "../src/shared/config/local-dev-tools";

test("development tools require a direct loopback development request", () => {
  for (const host of ["localhost:2983", "127.0.0.1", "[::1]:2983"]) {
    const headers = new Headers({ host, "x-forwarded-host": host });
    assert.equal(localDevToolsEnabled(headers, "development"), true);
    assert.equal(localDevToolsEnabled(headers, "production"), false);
  }
  for (const headers of [
    new Headers(),
    new Headers({ host: "preview.example.org" }),
    new Headers({ host: "localhost.example.org" }),
    new Headers({ host: "localhost", "x-forwarded-host": "preview.example.org, localhost" }),
    new Headers({ host: "localhost", "cf-connecting-ip": "192.0.2.1" }),
  ]) {
    assert.equal(localDevToolsEnabled(headers, "development"), false);
  }
});

test("the Host guards the development pages and keeps canvas and share entry points available", () => {
  const matches = (url: string) => unstable_doesMiddlewareMatch({ config, url });
  for (const path of [
    "/sec-collector", "/sec-modeling", "/sec-viewer?cik=1", "/dart-collector",
    "/chat", "/deep-agent-chat", "/langgraph-dev-chat", "/fastapi-chat",
    "/open-ui", "/open-ui/catalog", "/open-ui/gallery", "/remotes/template", "/remotes/todo",
  ]) assert.equal(matches(path), true, path);
  for (const path of ["/", "/desk", "/research-canvas?share=example", "/api/research-canvas/shares"]) {
    assert.equal(matches(path), false, path);
  }
});

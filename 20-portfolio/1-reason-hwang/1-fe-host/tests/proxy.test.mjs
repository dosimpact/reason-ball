import assert from "node:assert/strict";
import { createServer } from "node:http";
import { once } from "node:events";
import process from "node:process";
import test from "node:test";
import { gzipSync, deflateSync, brotliCompressSync } from "node:zlib";
import { require as load } from "tsx/cjs/api";

const upstreams = {
  "fastapi-langgraph": "FASTAPI_RUNTIME_API_URL",
  "langgraph-runtime": "LANGGRAPH_RUNTIME_API_URL",
  langgraph: "LANGGRAPH_INTERNAL_API_URL",
  "remote-proxy": "REMOTE_BFF_URL",
};

test("proxy response headers describe the decoded bytes for each upstream", async t => {
  const encoders = { gzip: gzipSync, br: brotliCompressSync, deflate: deflateSync };
  const server = createServer((req, res) => {
    const encoding = req.url.slice(1);
    const payload = encoders[encoding]('{"ok":true}');
    res.writeHead(200, { "content-encoding": encoding, "content-length": payload.length, "x-id": "fixture" });
    res.end(payload);
  });
  server.listen(0, "127.0.0.1");
  t.after(() => server.close());
  await once(server, "listening");
  for (const [route, key] of Object.entries(upstreams)) {
    const original = process.env[key];
    process.env[key] = "http://127.0.0.1:" + server.address().port;
    t.after(() => {
      if (original === undefined) delete process.env[key];
      else process.env[key] = original;
    });
    const handler = load("../src/_app/api/" + route + "/[...path]/route.ts", import.meta.url);
    for (const encoding of Object.keys(encoders)) {
      const context = { params: Promise.resolve({ path: [encoding] }) };
      for (const method of ["GET", "HEAD"]) {
        const request = Object.assign(new globalThis.Request("http://localhost/", { method }), { nextUrl: { search: "" } });
        const response = await handler[method](request, context);
        assert.equal(response.headers.get("x-id"), "fixture");
        assert.equal(response.headers.get("content-encoding"), method === "HEAD" ? encoding : null, route);
        assert.equal(response.headers.has("content-length"), false);
        assert.equal(await response.text(), method === "HEAD" ? "" : '{"ok":true}');
      }
    }
  }
});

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
    assert.equal(req.headers.cookie, undefined);
    assert.equal(req.headers["last-event-id"], "41");
    assert.equal(req.headers.authorization, undefined);
    res.setHeader("set-cookie", "upstream=blocked");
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
        const request = Object.assign(new globalThis.Request("http://localhost/", { method, headers: { "last-event-id": "41", cookie: "session=private", authorization: "Bearer private" } }), { nextUrl: { search: "" } });
        const response = await handler[method](request, context);
        assert.equal(response.headers.get("set-cookie"), null);
        assert.equal(response.headers.get("x-id"), "fixture");
        assert.equal(response.headers.get("content-encoding"), method === "HEAD" ? encoding : null, route);
        assert.equal(response.headers.has("content-length"), false);
        assert.equal(await response.text(), method === "HEAD" ? "" : '{"ok":true}');
      }
    }
  }
});

const { graphAccess } = load("../src/_app/api/graph-access.ts", import.meta.url);
const id = "8db022e4-b65d-42d2-9be4-49bcfea0e128";
const graph = "research_canvas_agent";
const target = new globalThis.URL("http://127.0.0.1:1");
function check(path, method, user, data, access = {}, canvasRuntime = true) {
  const request = new globalThis.Request(target, { method, body: JSON.stringify(data) });
  return graphAccess(request, path.split("/"), target, canvasRuntime, async () => ({
    canvasUser: async () => user,
    ownsThread: async (subject, key) => subject === "A" && key === id,
    ...access,
  }));
}

test("private canvas paths require both session and ownership, including runs", async () => {
  for (const [method, path] of [
    ["GET", "threads/" + id], ["DELETE", "threads/" + id],
    ["GET", "threads/" + id + "/runs"], ["GET", "threads/" + id + "/runs/run/stream"],
    ["POST", "threads/" + id + "/runs/stream"], ["POST", "threads/" + id + "/runs/run/cancel"],
    ["GET", "research-canvas/drafts/" + id], ["PATCH", "research-canvas/drafts/" + id],
  ]) {
    assert.equal((await check(path, method, null)).status, 401);
    assert.equal((await check(path, method, "B")).status, 404);
    assert.equal((await check(path, method, "A", undefined, {}, false)).status, 404);
  }
  for (const path of ["threads/search", "threads/prune", "runs/cancel", "threads/" + id + "/copy", "trackers/v1/projects"]) {
    assert.equal((await check(path, "POST", "A")).status, 404);
  }
  assert.equal((await check("trackers/v1/projects", "GET", "A")).status, 404);
  assert.equal((await check("trackers/v1/projects", "GET", null, undefined, {}, false)).status, 404);
  for (const suffix of ["runs", "runs/run/stream"]) {
    assert.deepEqual(await check("threads/" + id + "/" + suffix, "GET", "A"), {});
  }
  assert.deepEqual(await check("research-canvas/data/fred", "GET", null), {});
});

test("only a Host-allocated ID can be created and only that draft can update its index", async () => {
  const metadata = { graph_id: graph };
  assert.equal((await check("threads", "POST", null, { metadata })).status, 401);
  assert.equal((await check("threads", "POST", "A", { metadata, thread_id: id })).status, 400);
  const removed = [];
  const created = await check("threads", "POST", "A", { metadata, if_exists: "do_nothing" }, {
    allocateThread: async () => id, removeThread: async (...args) => removed.push(args),
  });
  assert.deepEqual(JSON.parse(created.body), { metadata, thread_id: id });
  await created.after(new globalThis.Response(null, { status: 409 }));
  assert.deepEqual(removed, [["A", id]]);
  const recorded = [];
  const draft = await check("research-canvas/drafts/" + id, "PATCH", "A", {}, {
    recordDraft: async (...args) => recorded.push(args),
  });
  const document = { id: "doc", threadId: id, title: "My title" };
  await draft.after(globalThis.Response.json({ revision: 1, document }));
  const refreshed = await check("research-canvas/drafts/" + id, "GET", "A", undefined, {
    recordDraft: async (...args) => recorded.push(args),
  });
  await refreshed.after(globalThis.Response.json({ revision: 2, document }));
  assert.deepEqual(recorded, [["A", id, document, 1, false], ["A", id, document, 2, true]]);
  const path = "threads/" + id + "/runs/stream";
  const allowed = { assistant_id: graph, input: { question: "hello" } };
  const stream = await check(path, "POST", "A", { ...allowed, config: { thread_id: "other" } });
  assert.deepEqual(JSON.parse(stream.body), allowed);
});

test("local development keeps separate host-chat runs but rejects a canvas identified by the backend", async t => {
  const previous = process.env.NODE_ENV;
  process.env.NODE_ENV = "development";
  t.after(() => {
    if (previous === undefined) delete process.env.NODE_ENV;
    else process.env.NODE_ENV = previous;
  });
  const assistant_id = "unified_chat_agent";
  let graph_id = assistant_id;
  t.mock.method(globalThis, "fetch", async () =>
    globalThis.Response.json({ metadata: { source: "host-chat", graph_id } }));
  for (const canvasRuntime of [true, false]) {
    const path = "threads/" + id + "/runs/stream";
    const data = { assistant_id, input: { messages: [] } };
    const stream = await check(path, "POST", null, data, {}, canvasRuntime);
    assert.deepEqual(JSON.parse(stream.body), data);
    assert.equal((await check(path, "POST", null, { assistant_id: graph }, {}, canvasRuntime)).status, 404);
  }
  graph_id = graph;
  assert.equal((await check("threads/" + id, "GET", null)).status, 401);
  assert.equal((await check("threads/" + id, "GET", "B")).status, 404);
});

import { URL } from "node:url";
// Isolated GoTrue + PostgREST test double. Only used by the owned test server.
import { createServer } from "node:http";
import { randomUUID } from "node:crypto";
import process from "node:process";
import { Buffer } from "node:buffer";

const sessions = new Map();
const threads = new Map();
const encode = value => Buffer.from(JSON.stringify(value)).toString("base64url");
let guests = 0;
createServer(async (req, res) => {
  const url = new URL(req.url, "http://localhost");
  const send = (status, data) => {
    res.writeHead(status, { "Content-Type": "application/json" });
    res.end(JSON.stringify(data));
  };
  if (url.pathname === "/auth/v1/signup") {
    const user = { id: randomUUID(), is_anonymous: true, role: "authenticated", aud: "authenticated" };
    const token = [encode({alg:"HS256",typ:"JWT"}), encode({sub:user.id,role:user.role,exp:Math.floor(Date.now()/1000)+3600}), "dGVzdA"].join(".");
    sessions.set(token, user);
    const threadCount = Number(process.env.FIXTURE_FIRST_GUEST_THREADS ?? 0);
    if (++guests === 1) {
      for (let index = 1; index <= threadCount; index++) {
        const threadId = `00000000-0000-4000-8000-${String(index).padStart(12, "0")}`;
        // Identical timestamps exercise the thread ID tie-breaker.
        threads.set(threadId, {
          user: user.id, thread_id: threadId, document_id: `history-${index}`,
          title: `History ${index}`, revision: 0, updated_at: "2026-12-13T03:02:01.123456+00:00",
        });
      }
    }
    return send(200, { user, access_token:token, refresh_token:randomUUID(), expires_in:3600, token_type:"bearer" });
  }
  const token = req.headers.authorization?.slice(7);
  const user = sessions.get(token);
  if (!user) return send(401, {message:"Unknown session"});
  if (url.pathname === "/auth/v1/user") return send(200,user);
  if (url.pathname === "/auth/v1/logout") {
    sessions.delete(token);
    return send(204);
  }
  if (url.pathname === "/rest/v1/rpc/allocate_canvas_thread") {
    const id = randomUUID();
    threads.set(id, { user:user.id, thread_id:id, revision:-1 });
    return send(200,id);
  }
  if (url.pathname === "/rest/v1/research_canvas_threads") {
    const id = url.searchParams.get("thread_id")?.slice(3);
    const revision = url.searchParams.get("revision");
    const rows = [...threads.values()].filter(row => row.user === user.id &&
      (!id || row.thread_id === id) &&
      (revision !== "gte.0" || row.revision >= 0) &&
      (!revision?.startsWith("lt.") || row.revision < Number(revision.slice(3))));
    if (req.method === "DELETE") {
      rows.forEach(row => threads.delete(row.thread_id));
      return send(204);
    }
    if (req.method === "PATCH") {
      let text = "";
      for await (const chunk of req) text += chunk;
      rows.forEach(row => Object.assign(row, JSON.parse(text)));
      return send(204);
    }
    const docId = url.searchParams.get("document_id")?.slice(3);
    const cursor = /^\(updated_at\.lt\.([^,]+),and\(updated_at\.eq\.\1,thread_id\.lt\.([\w-]+)\)\)$/.exec(url.searchParams.get("or") ?? "");
    if (url.searchParams.has("or") && !cursor) return send(400, { message: "Invalid cursor filter" });
    const matches = rows.filter(row =>
      (!docId || row.document_id === docId) &&
      (!cursor || row.updated_at < cursor[1] || (row.updated_at === cursor[1] && row.thread_id < cursor[2]))
    );
    if (url.searchParams.get("order") === "updated_at.desc,thread_id.desc") {
      matches.sort((first, second) => second.updated_at.localeCompare(first.updated_at) || second.thread_id.localeCompare(first.thread_id));
    }
    const limit = Number(url.searchParams.get("limit") ?? matches.length);
    return send(200,matches.slice(0, limit).map(row => id ? {thread_id:row.thread_id} :
      {threadId:row.thread_id,id:row.document_id,title:row.title,updatedAt:row.updated_at}));
  }
  return send(404,{});
}).listen(Number(process.env.FIXTURE_PORT ?? 32987), "127.0.0.1");

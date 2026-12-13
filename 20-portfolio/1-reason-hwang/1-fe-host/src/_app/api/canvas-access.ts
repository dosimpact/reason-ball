import { cookies } from "next/headers";
import { z } from "zod/v4";
import { canvasAuth } from "@/shared/config";

export async function canvasClient(writable = false) {
  const jar = await cookies();
  return canvasAuth({
    getAll: () => jar.getAll(),
    setAll: changes => {
      // Middleware persists refreshes. Only explicit login/logout writes here.
      if (writable) for (const { name, value, options } of changes) jar.set(name, value, options);
    },
  });
}

export async function canvasUser() {
  const client = await canvasClient();
  if (!client) return null;
  const { data, error } = await client.auth.getClaims();
  return !error && data?.claims.role === "authenticated" ? data.claims.sub : null;
}

const table = "research_canvas_threads";
async function database() {
  const client = await canvasClient();
  if (!client) throw new Error("Canvas authentication unavailable");
  return client;
}

export async function ownsThread(userId: string, threadId: string) {
  const { data, error } = await (await database()).from(table).select("thread_id")
    .eq("user_id", userId).eq("thread_id", threadId).maybeSingle();
  if (error) throw new Error("Thread lookup unavailable");
  return !!data;
}

export async function allocateThread(userId: string): Promise<string> {
  const { data, error } = await (await database()).rpc("allocate_canvas_thread");
  if (error || typeof data !== "string" || !(await ownsThread(userId, data))) {
    throw new Error("Thread allocation failed");
  }
  return data;
}

export async function recordDraft(
  userId: string, threadId: string, document: { id: string; title: string },
  revision: number, refreshHistory: boolean,
) {
  const { error } = await (await database()).from(table).update({
    document_id: document.id, title: document.title, revision,
    ...(refreshHistory ? { updated_at: new Date().toISOString() } : {}),
  }).eq("user_id", userId).eq("thread_id", threadId).lt("revision", revision);
  if (error) throw new Error("Thread index unavailable");
}

export async function removeThread(userId: string, threadId: string) {
  const { error } = await (await database()).from(table).delete().eq("user_id", userId).eq("thread_id", threadId);
  if (error) throw new Error("Thread removal failed");
}

const threadPageSize = 20;
const threadCursor = z.object({
  updatedAt: z.iso.datetime({ offset: true }),
  threadId: z.uuid(),
});

function decodeThreadCursor(encoded: string | null) {
  if (encoded === null) return undefined;
  if (!/^[a-zA-Z0-9_-]{1,256}$/.test(encoded)) return null;
  try {
    const parsed = threadCursor.safeParse(JSON.parse(Buffer.from(encoded, "base64url").toString("utf8")));
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

export async function listThreads(request: Request) {
  const user = await canvasUser();
  if (!user) return Response.json({ error: "Sign in required" }, { status: 401 });
  const params = new URL(request.url).searchParams;
  const cursor = decodeThreadCursor(params.get("cursor"));
  const id = params.get("id");
  if (cursor === null || (id !== null && (id.length === 0 || id.length > 512))) {
    return Response.json({ error: "Invalid thread index parameters" }, { status: 400 });
  }

  const client = await database();
  const savedThreads = () => client.from(table).select("threadId:thread_id,id:document_id,title,updatedAt:updated_at")
    .eq("user_id", user).gte("revision", 0);
  let page = savedThreads()
    .order("updated_at", { ascending: false })
    .order("thread_id", { ascending: false })
    .limit(threadPageSize + 1);
  if (cursor) {
    const { updatedAt, threadId } = cursor;
    page = page.or(`updated_at.lt.${updatedAt},and(updated_at.eq.${updatedAt},thread_id.lt.${threadId})`);
  }

  const [{ data, error }, match] = await Promise.all([
    page,
    id && !cursor ? savedThreads().eq("document_id", id)
      .order("updated_at", { ascending: false }).order("thread_id", { ascending: false })
      .limit(1).maybeSingle() : null,
  ]);
  if (error || match?.error) return Response.json({ error: "Thread index unavailable" }, { status: 503 });

  const items = data.slice(0, threadPageSize);
  const last = items.at(-1);
  const nextCursor = last && data.length > threadPageSize
    ? Buffer.from(JSON.stringify({ updatedAt: last.updatedAt, threadId: last.threadId })).toString("base64url")
    : null;
  return Response.json({ items, nextCursor, threadId: match?.data?.threadId }, {
    headers: { "Cache-Control": "private, no-store" },
  });
}

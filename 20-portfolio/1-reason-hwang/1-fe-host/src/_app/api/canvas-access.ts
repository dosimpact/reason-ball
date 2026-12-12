import { cookies } from "next/headers";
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

export async function recordDraft(userId: string, threadId: string, document: { id: string; title: string }, revision: number) {
  const { error } = await (await database()).from(table).update({
    document_id: document.id, title: document.title, revision, updated_at: new Date().toISOString(),
  }).eq("user_id", userId).eq("thread_id", threadId).lt("revision", revision);
  if (error) throw new Error("Thread index unavailable");
}

export async function removeThread(userId: string, threadId: string) {
  const { error } = await (await database()).from(table).delete().eq("user_id", userId).eq("thread_id", threadId);
  if (error) throw new Error("Thread removal failed");
}

export async function listThreads() {
  const user = await canvasUser();
  if (!user) return Response.json({ error: "Sign in required" }, { status: 401 });
  const { data, error } = await (await database()).from(table)
    .select("threadId:thread_id,id:document_id,title,updatedAt:updated_at")
    .eq("user_id", user).gte("revision", 0).order("updated_at", { ascending: false });
  return error ? Response.json({ error: "Thread index unavailable" }, { status: 503 })
    : Response.json({ items: data }, { headers: { "Cache-Control": "private, no-store" } });
}

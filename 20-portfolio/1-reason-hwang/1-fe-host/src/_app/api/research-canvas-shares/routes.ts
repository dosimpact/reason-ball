import { z } from "zod/v4";
import { projectLiveCanvas, pruneCanvasPublication, validateCanvasBlockStructure } from "@/_pages/research-canvas";
import { researchCanvasSnapshot } from "@/shared/lib/research-canvas-snapshot";
import { canvasUser, ownsThread } from "../canvas-access";
import { browse, findLiveShare, manage, publicationsByOwner, publish, refreshLiveListing, revokeLiveShare, saveLiveShare, view } from "./store";

const metadata = z.object({
  title: z.string().trim().min(1).max(180),
  topic: z.string().trim().max(120),
  listed: z.boolean(),
});
const publication = metadata.extend({
  listed: z.boolean().default(true),
  topic: z.string().trim().max(120).default(""),
  snapshot: researchCanvasSnapshot.refine((value) => value.blocks.length > 0),
});
const response = (value: unknown, status = 200) =>
  Response.json(value, { status, headers: { "Cache-Control": "no-store" } });
type Context = { params: Promise<{ id: string }> };
async function body(request: Request) {
  const reader = request.body?.getReader();
  if (!reader) return null;
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const next = await reader.read();
    if (next.done) break;
    size += next.value.byteLength;
    if (size > 8 * 1024 * 1024) {
      await reader.cancel();
      return null;
    }
    chunks.push(next.value);
  }
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    return null;
  }
}
export function list(request: Request) {
  const p = new URL(request.url).searchParams;
  return response({
    items: browse(
      p.get("q") ?? "",
      p.get("topic") ?? "",
      p.get("sort") === "popular",
      p.get("kind") ?? "",
    ),
  });
}
const unauthorized = () => response({ error: "Login required" }, 401);

export async function owners() {
  const userId = await canvasUser();
  return userId ? response({ items: publicationsByOwner(userId) }) : unauthorized();
}

export async function create(request: Request) {
  const userId = await canvasUser();
  if (!userId) return unauthorized();
  const result = publication.safeParse(await body(request));
  if (!result.success) return response({ error: "Invalid Research Canvas snapshot" }, 400);
  const { title, topic, listed, snapshot } = result.data;
  let current;
  try {
    if (snapshot.program !== undefined) validateCanvasBlockStructure(snapshot.program);
    current = pruneCanvasPublication(snapshot);
  } catch {
    return response({ error: "Invalid Research Canvas snapshot" }, 400);
  }
  if (!publication.shape.snapshot.safeParse(current).success) return response({ error: "Invalid Research Canvas snapshot" }, 400);
  return response(publish(userId, title, topic, listed, current), 201);
}
async function read(context: Context, imported: boolean) {
  const data = view((await context.params).id, imported);
  if (!data) return response({ error: "Research Canvas not found" }, 404);
  const snapshot = researchCanvasSnapshot.safeParse("snapshot" in data ? data.snapshot : undefined);
  if (!snapshot.success) return response({ error: "Invalid Research Canvas snapshot" }, 400);
  return response({ ...data, snapshot: pruneCanvasPublication(snapshot.data, true) });
}
export const get = (_: Request, context: Context) => read(context, false);
export async function copy(_: Request, context: Context) {
  return await canvasUser() ? read(context, true) : unauthorized();
}
export async function update(request: Request, context: Context) {
  const userId = await canvasUser();
  if (!userId) return unauthorized();
  const id = (await context.params).id;
  const patch =
    request.method === "PATCH"
      ? metadata
          .partial()
          .strict()
          .safeParse(await body(request))
      : undefined;
  if (patch && !patch.success)
    return response({ error: "Invalid metadata" }, 400);
  return manage(id, userId, patch?.data)
    ? response({ ok: true })
    : response({ error: "Research Canvas unavailable" }, 404);
}

const liveSettings = metadata.pick({ listed: true, topic: true }).strict();
const liveDraft = z.object({
  document: researchCanvasSnapshot.safeExtend({ title: z.string() }),
  revision: z.number().int().nonnegative(),
});
const uuidThreadId = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
type DashboardContext = { params: Promise<{ threadId: string }> };
type SharedContext = { params: Promise<{ shareId: string }> };
const missing = () => response({ error: "Research Canvas not found" }, 404);
const unavailable = () => response({ error: "Research Canvas draft unavailable" }, 502);

async function currentDraft(threadId: string) {
  const runtime = process.env.FASTAPI_RUNTIME_API_URL ?? "http://127.0.0.1:2981";
  try {
    const upstream = await fetch(`${runtime.replace(/\/$/, "")}/research-canvas/drafts/${encodeURIComponent(threadId)}`, {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (upstream.status === 404) return null;
    if (!upstream.ok) throw new Error("Research Canvas draft request failed");
    const { document: { title, ...fields }, revision } = liveDraft.parse(await upstream.json());
    const snapshot = projectLiveCanvas(fields);
    const kinds = [...new Set(snapshot.blocks.map(block => block.query?.type ?? "static"))];
    return { title, revision, snapshot, kinds };
  } catch {
    return undefined;
  }
}

function settings(share: { id: string; listed: boolean; topic: string }) {
  const { id, listed, topic } = share;
  return { id, listed, topic };
}

async function dashboardThreadId(context: DashboardContext) {
  const userId = await canvasUser();
  if (!userId) return unauthorized();
  const threadId = (await context.params).threadId.toLowerCase();
  if (!uuidThreadId.test(threadId) || !await ownsThread(userId, threadId)) return missing();
  return threadId;
}

export async function readLiveSettings(_: Request, context: DashboardContext) {
  const threadId = await dashboardThreadId(context);
  if (typeof threadId !== "string") return threadId;
  const share = findLiveShare("threadId", threadId);
  return response(share && settings(share));
}

export async function writeLiveSettings(request: Request, context: DashboardContext) {
  const threadId = await dashboardThreadId(context);
  if (typeof threadId !== "string") return threadId;
  const input = liveSettings.safeParse(await body(request));
  if (!input.success) return response({ error: "Invalid Research Canvas share settings" }, 400);
  const draft = await currentDraft(threadId);
  if (draft === null) return missing();
  if (!draft) return unavailable();
  return response(settings(saveLiveShare(threadId, input.data.listed, input.data.topic, draft)));
}

export async function deleteLiveSettings(_: Request, context: DashboardContext) {
  const threadId = await dashboardThreadId(context);
  if (typeof threadId !== "string") return threadId;
  revokeLiveShare(threadId);
  return new Response(null, { status: 204, headers: { "Cache-Control": "no-store" } });
}

export async function readLiveShare(_: Request, context: SharedContext) {
  const { shareId } = await context.params;
  const share = findLiveShare("id", shareId);
  if (!share) return missing();
  const draft = await currentDraft(share.threadId);
  const current = findLiveShare("id", shareId);
  if (!current || draft === null) return missing();
  if (!draft) return unavailable();
  refreshLiveListing(shareId, draft);
  const { title, revision, snapshot } = draft;
  return response({ ...settings(current), title, updatedAt: current.updatedAt, revision, snapshot });
}

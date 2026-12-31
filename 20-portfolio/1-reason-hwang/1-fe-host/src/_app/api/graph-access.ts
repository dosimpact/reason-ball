import { z } from "zod/v4";
import { localDevToolsEnabled } from "../../shared/config";

const graph = "research_canvas_agent";
const uuid = z.uuid();
const json = z.record(z.string(), z.unknown());
const thread = z.object({ thread_id: uuid });
const chat = z.object({ metadata: z.object({ source: z.literal("host-chat"), graph_id: z.string().min(1) }) });
const draft = z.object({
  document: z.object({ id: z.string(), title: z.string(), threadId: uuid }),
  revision: z.number().int(),
});

type Access = Pick<typeof import("./canvas-access"),
  "canvasUser" | "ownsThread" | "allocateThread" | "removeThread" | "recordDraft">;
type Forward = {
  body?: string;
  after?: (response: Response) => Promise<void>;
  rollback?: () => Promise<void>;
};
function deny(status = 404) {
  return Response.json({ error: status === 401 ? "Login required" : "Request unavailable" },
    { status, headers: { "Cache-Control": "private, no-store" } });
}

async function payload(request: Request) {
  return json.safeParse(await request.json().catch(() => null)).data;
}

// Shared runtime also serves local development chat. Trust only stored metadata,
// never the caller's claim that an existing thread is a development thread.
async function isChat(target: URL, id: string, signal: AbortSignal) {
  const response = await fetch(new URL("/threads/" + id, target), {
    cache: "no-store", redirect: "manual", signal,
  });
  if (!response.ok) return false;
  const result = chat.safeParse(await response.json());
  return result.success && result.data.metadata.graph_id !== graph;
}

async function createThread(request: Request, canvasRuntime: boolean, access: () => Promise<Access>) {
  const data = await payload(request);
  if (!data || data.thread_id !== undefined) return deny(400);
  const metadata = json.safeParse(data.metadata).data;
  if (localDevToolsEnabled() && chat.safeParse(data).success && metadata?.graph_id !== graph && data.graph_id !== graph) {
    return { body: JSON.stringify({ metadata }) };
  }
  if (!canvasRuntime || (metadata?.graph_id ?? data.graph_id) !== graph) return deny();
  const { canvasUser, allocateThread, removeThread } = await access();
  const user = await canvasUser();
  if (!user) return deny(401);
  const id = await allocateThread(user);
  return {
    body: JSON.stringify({ thread_id: id, metadata: { graph_id: graph } }),
    rollback: () => removeThread(user, id),
    after: async (response: Response) => {
      if (!response.ok) return removeThread(user, id);
      if (thread.parse(await response.clone().json()).thread_id !== id) {
        await removeThread(user, id);
        throw new Error("Unexpected thread ID");
      }
    },
  };
}

export async function graphAccess(
  request: Request, path: string[], target: URL, canvasRuntime: boolean,
  access: () => Promise<Access> = () => import("./canvas-access"),
): Promise<Forward | Response> {
  const [resource, key, operation] = path;
  const method = request.method;
  // No global run/search/prune APIs or alternate invocation channels (including trackers).
  if (["runs", "crons", "mcp", "a2a", "trackers"].includes(resource)) return deny();
  if (resource === "assistants" && method !== "GET" &&
      !(method === "POST" && path.length === 2 && ["search", "count"].includes(key))) return deny();
  if (["research-canvas", "desk"].includes(resource) && key === "data") {
    // Public shares re-run market queries. Skills and availability are workspace data.
    if (method !== "GET" || path.length !== 3) return deny();
    if (["skills", "sec-pilot-availability"].includes(operation) && !await (await access()).canvasUser()) {
      return deny(401);
    }
    return {};
  }
  const isDraft = resource === "research-canvas" && key === "drafts";
  if (!isDraft && resource !== "threads") return {};
  if (resource === "threads" && method === "POST") {
    if (!key) return createThread(request, canvasRuntime, access);
    if (key === "search" && path.length === 2 && localDevToolsEnabled()) {
      const data = await payload(request);
      const filter = chat.safeParse(data);
      if (!filter.success || filter.data.metadata.graph_id === graph) return deny();
      return { body: JSON.stringify({ metadata: filter.data.metadata, limit: 50, sort_by: "updated_at", sort_order: "desc" }) };
    }
  }

  const id = isDraft ? operation : key;
  if (!uuid.safeParse(id).success) return deny();
  const canvas = canvasRuntime ? await access() : null;
  const user = await canvas?.canvasUser();
  const owned = canvas && user && await canvas.ownsThread(user, id);
  if (!owned) {
    if (isDraft || !localDevToolsEnabled() || !await isChat(target, id, request.signal)) {
      return deny(canvasRuntime && !user ? 401 : 404);
    }
  } else {
    const { recordDraft, removeThread } = canvas;
    if (isDraft) {
      if (path.length !== 3 || !["GET", "PATCH"].includes(method)) return deny();
      return { after: async response => {
        if (!response.ok) return;
        const result = draft.parse(await response.clone().json());
        if (result.document.threadId !== id) throw new Error("Unexpected draft ID");
        // Draft PATCH already indexes manual edits. A newer revision observed on
        // GET normally comes from a completed graph turn.
        await recordDraft(user, id, result.document, result.revision, method === "GET");
      } };
    }
    if (path.length === 2 && method === "DELETE") {
      return { after: async response => { if (response.ok) await removeThread(user, id); } };
    }
  }
  const tail = path.slice(2).join("/");
  if (method === "GET" && /^(?:|state|runs|runs\/[\w-]+(?:\/stream)?)$/.test(tail)) return {};
  if (method === "POST" && /^runs\/[\w-]+\/cancel$/.test(tail)) return {};
  if (method === "POST" && tail === "runs/stream") {
    const data = await payload(request);
    if (!data || typeof data.assistant_id !== "string" || (data.assistant_id === graph) !== Boolean(owned)) return deny();
    const { assistant_id, input, stream_mode, on_disconnect } = data;
    return { body: JSON.stringify({ assistant_id, input, stream_mode, on_disconnect }) };
  }
  return deny();
}

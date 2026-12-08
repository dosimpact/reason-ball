import { z } from "zod/v4";
import { pruneCanvasPublication, validateCanvasBlockStructure } from "@/_pages/research-canvas";
import { researchCanvasSnapshot } from "@/shared/lib/research-canvas-snapshot";
import { browse, manage, publish, view } from "./store";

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
export async function create(request: Request) {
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
  return response(publish(title, topic, listed, current), 201);
}
async function read(context: Context, imported: boolean) {
  const data = view((await context.params).id, imported);
  if (!data) return response({ error: "Research Canvas not found" }, 404);
  const snapshot = researchCanvasSnapshot.safeParse("snapshot" in data ? data.snapshot : undefined);
  if (!snapshot.success) return response({ error: "Invalid Research Canvas snapshot" }, 400);
  return response({ ...data, snapshot: pruneCanvasPublication(snapshot.data, true) });
}
export const get = (_: Request, context: Context) => read(context, false);
export const copy = (_: Request, context: Context) => read(context, true);
export async function update(request: Request, context: Context) {
  const token = /^Bearer (\S+)$/.exec(
    request.headers.get("Authorization") ?? "",
  )?.[1];
  if (!token) return response({ error: "Owner credential required" }, 403);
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
  return manage(id, token, patch?.data)
    ? response({ ok: true })
    : response({ error: "Research Canvas unavailable" }, 404);
}

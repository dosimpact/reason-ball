import type { NextRequest } from "next/server";
import { requireTrackerUser } from "@/_app/api/trackers-access";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const NO_STORE = { "Cache-Control": "private, no-store" };
const ALLOWED_SUBPATHS = new Set([
  "series",
  "history",
  "score-history",
  "correlations",
  "regression",
  "model-comparison",
]);
const ALLOWED_QUERY_KEYS = new Set(["snapshotId", "key", "pair", "years", "lag", "model"]);

function isValidTrackerPath(parts: string[]): boolean {
  if (parts.some(part => !part || part === "." || part === ".." || /[\\/%?#\s]/.test(part))) {
    return false;
  }
  if (parts.length === 1 && parts[0] === "projects") return true;
  if (parts.length === 2 && parts[0] === "projects" && /^[a-z0-9][a-z0-9_-]{0,31}$/.test(parts[1])) {
    return true;
  }
  if (
    parts.length === 3 &&
    parts[0] === "projects" &&
    /^[a-z0-9][a-z0-9_-]{0,31}$/.test(parts[1]) &&
    ALLOWED_SUBPATHS.has(parts[2])
  ) {
    return true;
  }
  return false;
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ path?: string[] }> },
) {
  const access = await requireTrackerUser();
  if (!access.ok) {
    return Response.json(
      { error: access.status === 401 ? "Sign in required" : "Trackers unavailable" },
      { status: access.status, headers: NO_STORE },
    );
  }

  const { path = [] } = await context.params;
  if (!isValidTrackerPath(path)) {
    return Response.json({ error: "Not found" }, { status: 404, headers: NO_STORE });
  }

  const baseUrl = process.env.FASTAPI_RUNTIME_API_URL ?? "http://127.0.0.1:2981";
  const target = new URL(baseUrl);
  target.pathname = `/trackers/v1/${path.join("/")}`;
  for (const [key, value] of request.nextUrl.searchParams.entries()) {
    if (ALLOWED_QUERY_KEYS.has(key)) target.searchParams.set(key, value);
  }

  let upstream: Response;
  try {
    const accept = request.headers.get("accept");
    const headers = new Headers({ host: target.host });
    if (accept) headers.set("accept", accept);
    upstream = await fetch(target, {
      method: "GET",
      headers,
      cache: "no-store",
      redirect: "manual",
      signal: request.signal,
    });
  } catch (error) {
    if (request.signal.aborted) {
      return new Response(null, { status: 499, headers: NO_STORE });
    }
    console.error("[trackers proxy] upstream error", error instanceof Error ? error.message : "unknown");
    return Response.json({ error: "Tracker backend unavailable" }, { status: 503, headers: NO_STORE });
  }

  const outgoing = new Headers();
  const contentType = upstream.headers.get("content-type");
  if (contentType) outgoing.set("content-type", contentType);
  outgoing.set("cache-control", "private, no-store");
  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: outgoing,
  });
}

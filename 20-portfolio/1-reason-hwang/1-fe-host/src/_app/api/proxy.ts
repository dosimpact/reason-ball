import type { NextRequest } from "next/server";
import { graphAccess } from "./graph-access";

const strippedHeaders = [
  "connection", "content-length", "keep-alive", "proxy-authenticate",
  "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade",
];

function requestHeaders(source: Headers) {
  const headers = new Headers();
  for (const name of ["accept", "content-type", "last-event-id", "range", "if-none-match", "if-modified-since"]) {
    const value = source.get(name);
    if (value) headers.set(name, value);
  }
  return headers;
}

function responseHeaders(response: Response) {
  const headers = new Headers(response.headers);
  headers.delete("set-cookie");
  for (const name of strippedHeaders) headers.delete(name);

  // Node fetch decompresses the stream but retains the upstream encoding header.
  // HEAD and 304 carry metadata for a representation without transferring a body.
  const encodings = headers.get("content-encoding")?.toLowerCase().split(",");
  if (response.body && encodings?.every(value => /^(gzip|x-gzip|br|deflate|x-deflate)$/.test(value.trim()))) {
    headers.delete("content-encoding");
  }
  return headers;
}

type RouteContext = { params: Promise<{ path?: string[] }> };

export function createProxy(baseUrl: string, service: "canvas" | "graph" | "bff") {
  return async function proxy(request: NextRequest, context: RouteContext) {
    const { path = [] } = await context.params;
    if (path.some(part => !part || part === "." || part === ".." || /[\\/%?#\s]/.test(part))) {
      return new Response(null, { status: 404 });
    }
    const target = new URL(baseUrl);
    target.pathname = "/" + path.join("/");
    target.search = request.nextUrl.search;
    const graph = service !== "bff";
    const headers = requestHeaders(request.headers);
    const guarded = graph ? await graphAccess(request, path, target, service === "canvas") : {};
    if (guarded instanceof Response) return guarded;
    if (guarded.body) headers.set("content-type", "application/json");
    headers.set("host", target.host);
    const { method } = request;
    const upstream = await fetch(target, {
      method,
      headers,
      body: method === "GET" || method === "HEAD" ? undefined : guarded.body ?? request.body,
      duplex: "half",
      redirect: "manual",
      ...(graph && { signal: request.signal, cache: "no-store" }),
    } as RequestInit & { duplex: "half" }).catch(async error => {
      await guarded.rollback?.();
      throw error;
    });

    await guarded.after?.(upstream);
    const outgoing = responseHeaders(upstream);
    if (graph) outgoing.set("cache-control", "private, no-store");
    return new Response(upstream.body, {
      status: upstream.status,
      statusText: upstream.statusText,
      headers: outgoing,
    });
  };
}

import type { NextRequest } from "next/server";

const strippedHeaders = [
  "connection", "content-length", "keep-alive", "proxy-authenticate",
  "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade",
];

function forwardedHeaders(source: Headers) {
  const headers = new Headers(source);
  for (const name of strippedHeaders) headers.delete(name);
  return headers;
}

function responseHeaders(response: Response) {
  const headers = forwardedHeaders(response.headers);
  // Node fetch decompresses the stream but retains the upstream encoding header.
  // HEAD and 304 carry metadata for a representation without transferring a body.
  const encodings = headers.get("content-encoding")?.toLowerCase().split(",");
  if (response.body && encodings?.every(value => /^(gzip|x-gzip|br|deflate|x-deflate)$/.test(value.trim()))) {
    headers.delete("content-encoding");
  }
  return headers;
}

type RouteContext = { params: Promise<{ path?: string[] }> };

export function createProxy(baseUrl: string, streamGraph = false) {
  return async function proxy(request: NextRequest, context: RouteContext) {
    const { path = [] } = await context.params;
    const target = new URL(baseUrl);
    target.pathname = "/" + path.join("/");
    target.search = request.nextUrl.search;
    const headers = forwardedHeaders(request.headers);
    headers.set("host", target.host);
    const { method } = request;
    const upstream = await fetch(target, {
      method,
      headers,
      body: method === "GET" || method === "HEAD" ? undefined : request.body,
      duplex: "half",
      redirect: "manual",
      ...(streamGraph && { signal: request.signal, cache: "no-store" }),
    } as RequestInit & { duplex: "half" });

    return new Response(upstream.body, {
      status: upstream.status,
      statusText: upstream.statusText,
      headers: responseHeaders(upstream),
    });
  };
}

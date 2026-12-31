import { canvasAuth } from "./src/shared/config/canvas-auth";
import { NextResponse, type NextRequest } from "next/server";
import { localDevToolsEnabled } from "./src/shared/config/local-dev-tools";

export async function middleware(request: NextRequest) {
  const path = request.nextUrl.pathname;
  if (
    path.startsWith("/api/") ||
    path === "/research-canvas" ||
    path === "/trackers" ||
    path.startsWith("/trackers/")
  ) {
    const origin = request.headers.get("origin");
    if (!["GET", "HEAD", "OPTIONS"].includes(request.method) && origin &&
        new URL(request.url).protocol + "//" + request.headers.get("host") !== origin) {
      return new NextResponse(null, { status: 403 });
    }
    let response = NextResponse.next();
    if (!path.startsWith("/api/auth/") && request.cookies.getAll().some(cookie => cookie.name.startsWith("sb-"))) {
      const client = canvasAuth({
        getAll: () => request.cookies.getAll(),
        setAll(changes, headers) {
          for (const { name, value } of changes) request.cookies.set(name, value);
          response = NextResponse.next({ request });
          for (const { name, value, options } of changes) response.cookies.set(name, value, options);
          for (const [key, value] of Object.entries(headers)) response.headers.set(key, value);
        },
      });
      await client?.auth.getClaims();
    }
    response.headers.set("Cache-Control", "private, no-store");
    return response;
  }
  if (localDevToolsEnabled()) return NextResponse.next();
  return new NextResponse(null, { status: 404, headers: { "Cache-Control": "private, no-store" } });
}

// Next statically extracts these route patterns during the build.
export const config = {
  matcher: [
    "/research-canvas", "/trackers", "/trackers/:path*",
    "/api/auth/:path*", "/api/trackers/:path*", "/api/research-canvas/:path*", "/api/desk/:path*",
    "/api/fastapi-langgraph/:path*",
    "/sec-collector", "/sec-modeling", "/sec-viewer", "/dart-collector",
    "/chat", "/deep-agent-chat", "/langgraph-dev-chat", "/fastapi-chat",
    "/open-ui/:path*", "/remotes/:path*",
  ],
};

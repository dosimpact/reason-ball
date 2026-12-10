import { NextResponse, type NextRequest } from "next/server";
import { localDevToolsEnabled } from "./src/shared/config/local-dev-tools";

export function middleware(request: NextRequest) {
  if (localDevToolsEnabled(request.headers)) return NextResponse.next();
  return new NextResponse(null, { status: 404, headers: { "Cache-Control": "private, no-store" } });
}

// Next statically extracts these route patterns during the build.
export const config = {
  matcher: [
    "/sec-collector", "/sec-modeling", "/sec-viewer", "/dart-collector",
    "/chat", "/deep-agent-chat", "/langgraph-dev-chat", "/fastapi-chat",
    "/open-ui/:path*", "/remotes/:path*",
  ],
};

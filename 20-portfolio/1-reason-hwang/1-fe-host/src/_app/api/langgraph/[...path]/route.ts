import { createProxy } from "../../proxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const proxy = createProxy(process.env.LANGGRAPH_INTERNAL_API_URL ?? "http://127.0.0.1:2024", "graph");

export { proxy as GET, proxy as HEAD, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE };

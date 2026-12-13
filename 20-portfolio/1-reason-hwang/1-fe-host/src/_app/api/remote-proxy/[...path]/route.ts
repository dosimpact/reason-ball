import { createProxy } from "../../proxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const proxy = createProxy(process.env.REMOTE_BFF_URL ?? "http://localhost:2801", "bff");

export { proxy as GET, proxy as HEAD, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE };

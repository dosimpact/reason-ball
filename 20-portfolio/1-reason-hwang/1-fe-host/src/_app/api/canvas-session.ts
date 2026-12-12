import { NextResponse } from "next/server";
import { canvasClient, canvasUser } from "./canvas-access";

function back(request: Request, error?: string) {
  const url = new URL("/research-canvas", request.url);
  if (error) url.searchParams.set("authError", error);
  return new NextResponse(null, { status: 303, headers: { Location: url.pathname + url.search, "Cache-Control": "private, no-store" } });
}

export async function login(request: Request) {
  if (await canvasUser()) return back(request);
  const client = await canvasClient(true);
  if (!client) return back(request, "config");
  const { error } = await client.auth.signInAnonymously();
  return back(request, error ? "login" : undefined);
}

export async function logout() {
  const client = await canvasClient(true);
  if (!client) return new Response(null, { status: 503 });
  const { error } = await client.auth.signOut({ scope: "local" });
  return new Response(null, { status: error ? 503 : 204 });
}

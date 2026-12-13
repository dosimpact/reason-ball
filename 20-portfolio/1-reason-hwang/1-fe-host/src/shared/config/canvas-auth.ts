import { createServerClient, type CookieMethodsServer } from "@supabase/ssr";

export function canvasAuth(cookies: CookieMethodsServer) {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  return url && key ? createServerClient(url, key, {
    cookies, cookieOptions: { httpOnly: true, sameSite: "lax", path: "/" },
  }) : null;
}

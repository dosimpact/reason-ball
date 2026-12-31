import { canvasUser } from "./canvas-access";

export function trackersEnabled(env: NodeJS.ProcessEnv = process.env): boolean {
  return env.TRACKERS_ENABLED === "true";
}

export async function requireTrackerUser(): Promise<
  | { ok: true; userId: string }
  | { ok: false; status: 401 | 404 }
> {
  if (!trackersEnabled()) return { ok: false, status: 404 };
  const userId = await canvasUser();
  if (!userId) return { ok: false, status: 401 };
  return { ok: true, userId };
}

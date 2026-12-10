import { z } from "zod/v4";
import { researchCanvasDocument, type ResearchCanvas } from "./research-canvas";
import { canonicalCanvasSnapshot } from "./canvas-program";
import type { Owned } from "../api/research-canvas";

const canvasesKey = "research-canvas-v1";
const ownersKey = "research-canvas-owners-v1";
const legacyCanvasesKey = "analysis-desk-v1";
const legacyOwnersKey = "analysis-desk-owners-v1";

export type CachedCanvas = ResearchCanvas & { serverSaved?: true };
const cachedCanvas = researchCanvasDocument.safeExtend({ serverSaved: z.literal(true).optional() });

function readCanvasList(key: string): CachedCanvas[] | undefined {
  try {
    const entries: unknown = JSON.parse(localStorage.getItem(key) ?? "null");
    if (!Array.isArray(entries)) return undefined;
    const valid = entries.flatMap(entry => {
      const canvas = cachedCanvas.safeParse(entry);
      return canvas.success ? [canonicalCanvasSnapshot(canvas.data)] : [];
    });
    return entries.length && !valid.length ? undefined : valid;
  } catch { return undefined; }
}

export function readCanvases(): CachedCanvas[] {
  return readCanvasList(canvasesKey) ?? readCanvasList(legacyCanvasesKey) ?? [];
}

export function writeCanvases(canvases: CachedCanvas[]) {
  localStorage.setItem(canvasesKey, JSON.stringify(canvases));
}

const ownerPrefix = "research-canvas-owner-v2:";
const revokedPrefix = "research-canvas-revoked-v2:";

export function isOwnerStorageKey(key: string | null) {
  return key === null || key === ownersKey || key === legacyOwnersKey
    || key.startsWith(ownerPrefix) || key.startsWith(revokedPrefix);
}

function parseOwnerValue(raw: string | null): unknown {
  try { return JSON.parse(raw ?? "null"); }
  catch { return undefined; }
}

function isOwner(item: unknown): item is Owned {
  return typeof item === "object" && item !== null
    && "id" in item && typeof item.id === "string"
    && "ownerToken" in item && typeof item.ownerToken === "string";
}

export function readOwners(): Owned[] {
  try {
    const current = parseOwnerValue(localStorage.getItem(ownersKey));
    const old = Array.isArray(current) ? current : parseOwnerValue(localStorage.getItem(legacyOwnersKey));
    const owners = new Map<string, Owned>();
    if (Array.isArray(old)) {
      for (const owner of old) if (isOwner(owner)) owners.set(owner.id, owner);
    }
    const revoked = new Set<string>();
    for (let index = 0; index < localStorage.length; index++) {
      const key = localStorage.key(index);
      if (key?.startsWith(revokedPrefix)) revoked.add(key.slice(revokedPrefix.length));
      if (!key?.startsWith(ownerPrefix)) continue;
      const id = key.slice(ownerPrefix.length);
      const raw = localStorage.getItem(key);
      if (raw === null) continue;
      const owner = parseOwnerValue(raw);
      if (isOwner(owner) && owner.id === id) owners.set(id, owner);
    }
    for (const id of revoked) owners.delete(id);
    return [...owners.values()];
  } catch { return []; }
}

export function writeOwner(id: string, owner: Owned | null) {
  if (owner) {
    if (localStorage.getItem(revokedPrefix + id) === null) localStorage.setItem(ownerPrefix + id, JSON.stringify(owner));
  } else {
    localStorage.setItem(revokedPrefix + id, "1");
    localStorage.removeItem(ownerPrefix + id);
  }
}

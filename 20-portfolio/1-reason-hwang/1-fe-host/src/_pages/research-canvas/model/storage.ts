import { researchCanvasDocument, type ResearchCanvas } from "./research-canvas";
import type { Owned } from "../api/research-canvas";

const canvasesKey = "research-canvas-v1";
const ownersKey = "research-canvas-owners-v1";
const legacyCanvasesKey = "analysis-desk-v1";
const legacyOwnersKey = "analysis-desk-owners-v1";

export function readCanvases(): ResearchCanvas[] {
  try {
    const entries: unknown = JSON.parse(localStorage.getItem(canvasesKey) ?? localStorage.getItem(legacyCanvasesKey) ?? "[]");
    if (!Array.isArray(entries)) return [];
    return entries.flatMap(entry => {
      const canvas = researchCanvasDocument.safeParse(entry);
      return canvas.success ? [canvas.data] : [];
    });
  } catch { return []; }
}

export function writeCanvases(canvases: ResearchCanvas[]) {
  localStorage.setItem(canvasesKey, JSON.stringify(canvases));
}

export function readOwners(): Owned[] {
  try {
    const items: unknown = JSON.parse(localStorage.getItem(ownersKey) ?? localStorage.getItem(legacyOwnersKey) ?? "[]");
    return Array.isArray(items) ? items.filter(owner => owner && typeof owner.id === "string" && typeof owner.ownerToken === "string") : [];
  } catch { return []; }
}

export function writeOwners(owners: Owned[]) {
  localStorage.setItem(ownersKey, JSON.stringify(owners));
}

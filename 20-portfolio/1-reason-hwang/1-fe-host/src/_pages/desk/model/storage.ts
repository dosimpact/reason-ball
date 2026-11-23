import { deskDocument, type Desk } from "./desk";
import type { Owned } from "../api/desk";

const desksKey = "analysis-desk-v1";
const ownersKey = "analysis-desk-owners-v1";

export function readDesks(): Desk[] {
  try {
    const entries: unknown = JSON.parse(localStorage.getItem(desksKey) ?? "[]");
    if (!Array.isArray(entries)) return [];
    return entries.flatMap(entry => {
      const desk = deskDocument.safeParse(entry);
      return desk.success ? [desk.data] : [];
    });
  } catch { return []; }
}

export function writeDesks(desks: Desk[]) {
  localStorage.setItem(desksKey, JSON.stringify(desks));
}

export function readOwners(): Owned[] {
  try {
    const items: unknown = JSON.parse(localStorage.getItem(ownersKey) ?? "[]");
    return Array.isArray(items) ? items.filter(owner => owner && typeof owner.id === "string" && typeof owner.ownerToken === "string") : [];
  } catch { return []; }
}

export function writeOwners(owners: Owned[]) {
  localStorage.setItem(ownersKey, JSON.stringify(owners));
}

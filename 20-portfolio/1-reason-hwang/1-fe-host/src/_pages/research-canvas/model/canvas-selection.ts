export const MAX_CANVAS_REFERENCES = 8;

export type CanvasSelectionMode = "single" | "toggle" | "range";
export type CanvasSelection = { ids: string[]; anchor?: string; limitReached?: boolean };

export function selectCanvasBlock(
  { ids, anchor }: CanvasSelection, orderedIds: string[], id: string, mode: CanvasSelectionMode, quoteId?: string,
): CanvasSelection {
  if (mode === "toggle") {
    if (ids.includes(id)) return retainCanvasSelection({ ids, anchor }, other => other !== id);
    return withinLimit({ ids, anchor }, { ids: [...ids, id], anchor: id }, quoteId);
  }
  if (mode === "range" && anchor) {
    const start = orderedIds.indexOf(anchor);
    const end = orderedIds.indexOf(id);
    if (start >= 0 && end >= 0) {
      return withinLimit({ ids, anchor }, { ids: orderedIds.slice(Math.min(start, end), Math.max(start, end) + 1), anchor }, quoteId);
    }
  }
  return { ids: [id], anchor: id };
}

export function canvasReferenceIds(ids: string[], quoteId?: string): string[] {
  return quoteId ? [quoteId, ...ids.filter(id => id !== quoteId)] : ids;
}

function withinLimit(previous: CanvasSelection, next: CanvasSelection, quoteId?: string): CanvasSelection {
  return canvasReferenceIds(next.ids, quoteId).length <= MAX_CANVAS_REFERENCES
    ? next
    : { ...previous, limitReached: true };
}

export function retainCanvasSelection(selection: CanvasSelection, keep: (id: string) => boolean): CanvasSelection {
  const ids = selection.ids.filter(keep);
  if (ids.length === selection.ids.length) return selection;
  return { ids, anchor: selection.anchor && ids.includes(selection.anchor) ? selection.anchor : ids.at(-1) };
}

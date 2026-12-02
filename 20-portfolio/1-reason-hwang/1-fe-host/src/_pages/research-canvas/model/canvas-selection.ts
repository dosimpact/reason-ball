export type CanvasSelectionMode = "single" | "toggle" | "range";
export type CanvasSelection = { ids: string[]; anchor?: string };

export function selectCanvasBlock(
  { ids, anchor }: CanvasSelection, orderedIds: string[], id: string, mode: CanvasSelectionMode,
): CanvasSelection {
  if (mode === "toggle") {
    if (ids.includes(id)) return retainCanvasSelection({ ids, anchor }, other => other !== id);
    return { ids: [...ids, id], anchor: id };
  }
  if (mode === "range" && anchor) {
    const start = orderedIds.indexOf(anchor);
    const end = orderedIds.indexOf(id);
    if (start >= 0 && end >= 0) {
      return { ids: orderedIds.slice(Math.min(start, end), Math.max(start, end) + 1), anchor };
    }
  }
  return { ids: [id], anchor: id };
}

export function retainCanvasSelection(selection: CanvasSelection, keep: (id: string) => boolean): CanvasSelection {
  const ids = selection.ids.filter(keep);
  if (ids.length === selection.ids.length) return selection;
  return { ids, anchor: selection.anchor && ids.includes(selection.anchor) ? selection.anchor : ids.at(-1) };
}

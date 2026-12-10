import { useState, type RefObject } from "react";

export function useCanvasReadingPosition(
  pane: RefObject<HTMLDivElement | null>, focusQuestion: () => void, activateCanvas: () => void,
) {
  const [blockId, setBlockId] = useState<string>();

  function askAboutSelection(id: string) {
    setBlockId(id);
    focusQuestion();
  }

  function restoreReadingPosition() {
    if (!blockId) return;
    activateCanvas();
    const block = pane.current?.querySelector<HTMLElement>(`[data-canvas-block="${CSS.escape(blockId)}"]`);
    (block ?? pane.current)?.focus({ preventScroll: true });
    setBlockId(undefined);
  }

  return { returnToReading: !!blockId, askAboutSelection, restoreReadingPosition, clearReadingPosition: () => setBlockId(undefined) };
}

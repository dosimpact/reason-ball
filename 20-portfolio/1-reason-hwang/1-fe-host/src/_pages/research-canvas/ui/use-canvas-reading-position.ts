import { useState, type RefObject } from "react";

type ReadingPosition = {
  blockId: string;
  scroll: { element: Element; top: number }[];
};

export function useCanvasReadingPosition(
  pane: RefObject<HTMLDivElement | null>, question: RefObject<HTMLTextAreaElement | null>,
) {
  const [position, setPosition] = useState<ReadingPosition>();

  function findBlock(id: string) {
    return pane.current?.querySelector<HTMLElement>(`[data-canvas-block="${CSS.escape(id)}"]`);
  }

  function askAboutSelection(id: string) {
    const block = findBlock(id);
    if (!block || !question.current) return;
    const scroll = [];
    for (let element: Element | null = block.parentElement; element; element = element.parentElement) {
      if (element === document.scrollingElement || element.scrollHeight > element.clientHeight) {
        scroll.push({ element, top: element.scrollTop });
      }
    }
    setPosition({ blockId: id, scroll });
    question.current.focus({ preventScroll: true });
    question.current.scrollIntoView({ block: "center" });
  }

  function restoreReadingPosition() {
    if (!position) return;
    const block = findBlock(position.blockId);
    (block ?? pane.current)?.focus({ preventScroll: true });
    for (const { element, top } of position.scroll) element.scrollTop = top;
    if (block) {
      const rect = block.getBoundingClientRect();
      if (rect.bottom <= 0 || rect.top >= window.innerHeight) block.scrollIntoView({ block: "center" });
    }
    setPosition(undefined);
  }

  return { returnToReading: !!position, askAboutSelection, restoreReadingPosition, clearReadingPosition: () => setPosition(undefined) };
}

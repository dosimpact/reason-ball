"use client";

import { useMemo, useRef } from "react";
import { ConversationText } from "@/shared/ui/agent-conversation";
import { Button } from "@/shared/ui/button";
import { CanvasBlockBoundary, CanvasBoundaryContext, CanvasGridContext, OutputView } from "@/shared/ui/intelligent-ui";
import { createCanvasTools } from "../model/canvas-tools";
import { renderCanvasProgram } from "../model/canvas-program";
import { indexInlineProgram, inlineProgramIncludesAnswer } from "../model/incremental-editing";
import type { Snapshot } from "../model/research-canvas";

export function ResearchCanvasInlineAnswer({ program, answer, state, busy, destination, onState, onPin, onMessage }: {
  program: string;
  answer?: string;
  state?: Snapshot["state"];
  busy: boolean;
  destination?: string;
  onState: (state: Record<string, unknown>) => void;
  onPin: (inline: Snapshot, id: string, state?: Snapshot["state"]) => void;
  onMessage: (message: string) => void;
}) {
  const inline = useMemo(() => {
    try { return indexInlineProgram(program); }
    catch { return undefined; }
  }, [program]);
  const source = useMemo(() => inline ? renderCanvasProgram(inline) : "", [inline]);
  const tools = useMemo(() => inline ? createCanvasTools(() => inline) : undefined, [inline]);
  const needsText = useMemo(() => answer && (!inline || !inlineProgramIncludesAnswer(program, answer)), [answer, inline, program]);
  const prose = answer && needsText && <div className="research-canvas-chat-answer"><span className="sr-only">답변 </span><ConversationText text={answer} /></div>;
  const currentState = useRef(state);
  currentState.current = state;

  if (!inline) return <>{prose}<p role="alert">답변의 OpenUI 블록을 표시할 수 없습니다.</p></>;
  return <div className="research-canvas-inline-answer">
    {prose}
    {inline.blocks.length > 0 && <p className="research-canvas-source">추가 위치 · {destination ?? "캔버스 최상위"}</p>}
    <CanvasGridContext.Provider value={(ids, children) => ids.map((id, index) =>
      <CanvasBlockBoundary key={id} id={id} title={inline.blocks.find(block => block.id === id)?.title ?? ""}>
        {children[index]}
      </CanvasBlockBoundary>
    )}>
      <CanvasBoundaryContext.Provider value={(id, title, children) => <section className="iui-canvas-item" aria-label={title}>
        <Button className="mb-2" type="button" variant="outline" size="xs" disabled={busy}
          onClick={() => onPin(inline, id, currentState.current)}>캔버스에 추가</Button>
        {children}
      </section>}>
        <OutputView program={source} tools={tools} initialState={state} busy={busy} onMessage={onMessage}
          onStateUpdate={value => { currentState.current = value; onState(value); }} />
      </CanvasBoundaryContext.Provider>
    </CanvasGridContext.Provider>
  </div>;
}

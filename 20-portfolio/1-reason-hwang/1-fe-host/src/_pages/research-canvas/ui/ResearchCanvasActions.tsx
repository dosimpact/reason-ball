"use client";

import { useRef, useState } from "react";
import { ArrowDownToLine, Copy, Ellipsis, LogOut, Redo2, Undo2 } from "lucide-react";
import { Button } from "@/shared/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/shared/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/shared/ui/dropdown-menu";
import { Textarea } from "@/shared/ui/textarea";
import { createToastManager, Toaster } from "@/shared/ui/toast";

type Props = {
  program?: string;
  busy: boolean;
  canUndo: boolean;
  canRedo: boolean;
  canPrint: boolean;
  canLogout: boolean;
  onHistory: (reverse: boolean) => void;
  onLogout: () => void;
};

export function ResearchCanvasActions({ program, busy, canUndo, canRedo, canPrint, canLogout, onHistory, onLogout }: Props) {
  const [notifications] = useState(() => createToastManager());
  const [manualCopy, setManualCopy] = useState("");
  const source = useRef<HTMLTextAreaElement>(null);

  async function copyProgram() {
    if (!program?.trim()) return;
    try {
      await navigator.clipboard.writeText(program);
    } catch {
      setManualCopy(program);
      return;
    }
    notifications.add({ type: "success", title: "캔버스 전체 OpenUI Lang을 복사했습니다." });
  }

  return <Toaster toastManager={notifications}>
    <DropdownMenu>
      <DropdownMenuTrigger disabled={busy} aria-label="캔버스 작업" title="캔버스 작업" render={<Button variant="ghost" size="icon-lg" className="research-canvas-document-button" />}>
        <Ellipsis aria-hidden="true" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="research-canvas-actions-menu">
        <DropdownMenuItem disabled={!canUndo} onClick={() => onHistory(true)}><Undo2 aria-hidden="true" /> 되돌리기</DropdownMenuItem>
        <DropdownMenuItem disabled={!canRedo} onClick={() => onHistory(false)}><Redo2 aria-hidden="true" /> 다시 실행</DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem disabled={!program?.trim()} onClick={copyProgram}><Copy aria-hidden="true" /> 전체 OpenUI Lang 복사</DropdownMenuItem>
        <DropdownMenuItem disabled={!canPrint} onClick={() => window.print()}><ArrowDownToLine aria-hidden="true" /> PDF / 인쇄</DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem disabled={!canLogout} onClick={onLogout}><LogOut /> 로그아웃</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
    <Dialog open={!!manualCopy} onOpenChange={open => { if (!open) setManualCopy(""); }}>
      <DialogContent initialFocus={source} className="sm:max-w-2xl">
        <DialogTitle>전체 OpenUI Lang 복사</DialogTitle>
        <DialogDescription>클립보드에 접근할 수 없습니다. 아래 코드를 직접 복사하세요.</DialogDescription>
        <Textarea ref={source} readOnly aria-label="캔버스 전체 OpenUI Lang" value={manualCopy}
          className="h-[50vh] min-w-0 font-mono" onFocus={event => event.currentTarget.select()} />
      </DialogContent>
    </Dialog>
  </Toaster>;
}

"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Share2 } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "@/shared/ui/dialog";
import { Input } from "@/shared/ui/input";
import { withBase } from "@/shared/ui/intelligent-ui";

import { getDashboardShare, revokeDashboardShare, saveDashboardShare, sharedDashboardPath, type DashboardShare } from "../api/research-canvas";

export function ResearchCanvasShareSettings({ threadId, title }: { threadId?: string; title: string }) {
  const [open, setOpen] = useState(false);
  const [share, setShare] = useState<DashboardShare | null | undefined>();
  const [listed, setListed] = useState(false);
  const [topic, setTopic] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const request = useRef<AbortController>(null);
  const linkInput = useRef<HTMLInputElement>(null);

  useEffect(() => () => request.current?.abort(), []);

  async function action(operation: (signal: AbortSignal) => Promise<DashboardShare | null>) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setWorking(true);
    setError("");
    setNotice("");
    try {
      const settings = await operation(controller.signal);
      if (controller.signal.aborted) return;
      setShare(settings);
      setListed(settings?.listed ?? false);
      setTopic(settings?.topic ?? "");
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "요청에 실패했습니다.");
    } finally {
      if (!controller.signal.aborted) setWorking(false);
    }
  }

  function changeOpen(next: boolean) {
    if (working && !next) return;
    setOpen(next);
    if (!next || !threadId) return;
    setShare(undefined);
    void action(signal => getDashboardShare(threadId, signal));
  }

  function save(event: FormEvent) {
    event.preventDefault();
    if (!threadId || working || share === undefined) return;
    void action(signal => saveDashboardShare(threadId, { listed, topic: topic.trim() }, signal));
  }

  const link = open && share ? new URL(withBase(sharedDashboardPath(share.id)), window.location.origin).href : "";

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(link);
      setNotice("공유 링크를 복사했습니다.");
    } catch {
      linkInput.current?.focus();
      linkInput.current?.select();
      setNotice("공유 링크를 복사하지 못했습니다. 선택한 링크를 복사해 주세요.");
    }
  }

  return <Dialog open={open} onOpenChange={changeOpen}>
    <DialogTrigger render={<Button size="sm" title="공유" aria-label="공유" disabled={!threadId} />}>
      <Share2 aria-hidden="true" /><span>공유</span>
    </DialogTrigger>
    <DialogContent showCloseButton={false} className="research-canvas-share-dialog">
      <DialogTitle className="text-base">대시보드 공유</DialogTitle>
      <DialogDescription>링크를 가진 사람은 아래 제목과 이후 저장되는 대시보드 변경 사항을 볼 수 있습니다. 제목을 바꾸려면 이 창을 닫고 캔버스 상단에서 제목을 수정한 뒤 공유하세요.</DialogDescription>
      <dl className="research-canvas-share-title">
        <dt>공개 제목</dt>
        <dd>{title}</dd>
      </dl>
      {error && <p role="alert">{error}</p>}
      {share === undefined && working && <p role="status">공유 설정을 불러오는 중…</p>}
      {share === undefined && error && threadId && <Button type="button" variant="outline" onClick={() => void action(signal => getDashboardShare(threadId, signal))}>
        다시 시도
      </Button>}
      {share !== undefined && <form className="grid gap-3" onSubmit={save}>
        <fieldset disabled={working} className="grid gap-3">
          <label className="grid gap-1">주제<Input maxLength={60} value={topic} onChange={event => setTopic(event.target.value)} /></label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={listed} onChange={event => setListed(event.target.checked)} /> 라이브러리에 표시</label>
        </fieldset>
        {share && <div className="grid gap-2">
          <div className="flex items-center gap-2">
            <Input ref={linkInput} className="min-w-0" aria-label="공유 링크" readOnly value={link} onFocus={event => event.target.select()} />
            <Button type="button" variant="outline" size="sm" disabled={working} onClick={() => void copyLink()}>링크 복사</Button>
          </div>
          <a className="underline underline-offset-2" href={link} target="_blank" rel="noreferrer">공유 대시보드 열기</a>
        </div>}
        {notice && <p role="status">{notice}</p>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={working || (!!share && listed === share.listed && topic.trim() === share.topic)}>{share ? "설정 저장" : "공유 링크 만들기"}</Button>
          {share && <Button type="button" variant="destructive" disabled={working} onClick={() => {
            if (!threadId || !window.confirm("이 대시보드의 공유 링크를 닫으시겠습니까?")) return;
            void action(async signal => {
              await revokeDashboardShare(threadId, signal);
              return null;
            });
          }}>공유 중지</Button>}
        </div>
      </form>}
      <DialogClose render={<Button className="justify-self-end" type="button" variant="outline" disabled={working} />}>닫기</DialogClose>
    </DialogContent>
  </Dialog>;
}

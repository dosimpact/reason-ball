"use client";

import Link from "next/link";
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";

import { Button } from "@/shared/ui/button";
import { getShare, importShare, listShares, sharedDashboardPath, stopShare, updateShare, type Listing, type Owned, type Published } from "../api/research-canvas";

type Props = {
  active: boolean;
  owners: Owned[];
  onOwner: (id: string, owner: Owned | null) => void;
  onOpen: (published: Published) => void;
  onImport: (published: Published) => Promise<void>;
};

export function ResearchCanvasLibrary({ active, owners, onOwner, onOpen, onImport }: Props) {
  const [tab, setTab] = useState<"library" | "owned">("library");
  const [query, setQuery] = useState("");
  const [topic, setTopic] = useState("");
  const [kind, setKind] = useState("");
  const [sort, setSort] = useState("updated");
  const [items, setItems] = useState<Listing[]>([]);
  const [edit, setEdit] = useState<Owned>();
  const [loading, setLoading] = useState(true);
  const [searchError, setSearchError] = useState("");
  const [working, setWorking] = useState(false);
  const [notice, setNotice] = useState("");
  const previewRequest = useRef<AbortController | null>(null);
  const previewOrigin = useRef<{ button: HTMLButtonElement; scrollY: number }>(null);

  useEffect(() => () => previewRequest.current?.abort(), []);

  useLayoutEffect(() => {
    if (!active || !previewOrigin.current) return;
    const { button, scrollY } = previewOrigin.current;
    button.focus({ preventScroll: true });
    window.scrollTo(0, scrollY);
  }, [active]);

  useEffect(() => {
    if (tab !== "library") return;
    const controller = new AbortController();
    setLoading(true);
    setSearchError("");
    const timer = window.setTimeout(() => {
      void listShares(query.trim(), topic.trim(), sort, controller.signal, kind)
        .then(results => { if (!controller.signal.aborted) setItems(results); })
        .catch(error => {
          if (!controller.signal.aborted) {
            setSearchError(error instanceof Error ? error.message : "캔버스를 찾지 못했습니다.");
          }
        })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, 180);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [tab, query, topic, sort, kind]);

  async function action(operation: () => Promise<void>, signal?: AbortSignal) {
    setWorking(true);
    setNotice("");
    try { await operation(); }
    catch (error) { if (!signal?.aborted) setNotice(error instanceof Error ? error.message : "요청에 실패했습니다."); }
    finally { if (!signal?.aborted) setWorking(false); }
  }

  function preview(id: string, button: HTMLButtonElement) {
    const controller = new AbortController();
    previewRequest.current = controller;
    void action(async () => {
      const item = await getShare(id, controller.signal);
      if (controller.signal.aborted) return;
      previewOrigin.current = { button, scrollY: window.scrollY };
      onOpen(item);
    }, controller.signal).finally(() => {
      if (previewRequest.current === controller) previewRequest.current = null;
    });
  }

  function save(event: FormEvent) {
    event.preventDefault();
    if (!edit) return;
    void action(async () => {
      await updateShare(edit, { title: edit.title, topic: edit.topic, listed: edit.listed });
      onOwner(edit.id, edit);
      setEdit(undefined);
    });
  }

  function changeTab(nextTab: typeof tab) {
    if (nextTab === tab) return;
    setTab(nextTab);
    setNotice("");
    setEdit(undefined);
  }

  const hasFilters = Boolean(query.trim() || topic.trim() || kind);
  const showResults = tab === "library" && !loading && !searchError;
  const visibleItems = tab === "owned" ? owners : showResults ? items : [];

  return <section hidden={!active} className="research-canvas-library" aria-label="캔버스 라이브러리">
    <div className="research-canvas-view-tabs">
      <Button variant={tab === "library" ? "default" : "outline"} aria-pressed={tab === "library"} disabled={working} onClick={() => changeTab("library")}>공개 캔버스</Button>
      <Button variant={tab === "owned" ? "default" : "outline"} aria-pressed={tab === "owned"} disabled={working} onClick={() => changeTab("owned")}>내가 공유한 캔버스</Button>
    </div>
    {notice && <p role="alert">{notice}</p>}
    {tab === "library" && <fieldset disabled={working} className="research-canvas-filters">
      <label>제목 검색<input value={query} onChange={event => setQuery(event.target.value)} placeholder="제목으로 찾기" /></label>
      <label>주제<input value={topic} onChange={event => setTopic(event.target.value)} placeholder="예: 시장 분석" /></label>
      <label>종류<select value={kind} onChange={event => setKind(event.target.value)}><option value="">전체</option><option value="price">가격</option><option value="sec">SEC</option><option value="fred">FRED</option><option value="static">정적 블록</option></select></label>
      <label>정렬<select value={sort} onChange={event => setSort(event.target.value)}><option value="updated">최근 업데이트순</option><option value="popular">가져오기 많은 순</option></select></label>
    </fieldset>}
    {tab === "library" && loading && <p role="status">캔버스를 찾고 있습니다…</p>}
    {tab === "library" && searchError && <p role="alert">{searchError}</p>}
    {showResults && !items.length && <p role="status">{hasFilters ? "검색 조건에 맞는 캔버스가 없습니다." : "아직 공개된 캔버스가 없습니다."}</p>}
    {tab === "owned" && !owners.length && <p>이 브라우저에서 발행한 캔버스가 없습니다.</p>}
    {visibleItems.map(item => <article className="research-canvas-listing" key={item.id}>
      <div className="research-canvas-listing-info"><h3>{item.title}</h3><p>{[item.topic, tab === "owned" && (item.listed ? "라이브러리 공개" : "링크로만 열기"), item.live ? "라이브 대시보드" : `가져오기 ${item.imports}회`].filter(Boolean).join(" · ")}</p></div>
      <div className="research-canvas-block-actions">
        {item.live
          ? <Link href={sharedDashboardPath(item.id)} className="underline underline-offset-2">대시보드 열기</Link>
          : <Button size="sm" variant="outline" disabled={working} onClick={event => preview(item.id, event.currentTarget)}>미리 보기</Button>}
        {tab === "library" && !item.live && <Button size="sm" disabled={working} onClick={() => void action(async () => onImport(await importShare(item.id)))}>내 캔버스로 가져오기</Button>}
        {tab === "owned" && <Button size="sm" disabled={working} onClick={() => setEdit(owners.find(owner => owner.id === item.id))}>관리</Button>}
      </div>
    </article>)}
    {edit && owners.some(owner => owner.id === edit.id) && <form className="research-canvas-publish" onSubmit={save}>
      <h3>공유 설정</h3>
      <label>제목<input value={edit.title} required maxLength={120} onChange={event => setEdit({ ...edit, title: event.target.value })} /></label>
      <label>주제<input value={edit.topic} maxLength={60} onChange={event => setEdit({ ...edit, topic: event.target.value })} /></label>
      <label className="research-canvas-check"><input type="checkbox" checked={edit.listed} onChange={event => setEdit({ ...edit, listed: event.target.checked })} /> 라이브러리에 공개</label>
      <div className="research-canvas-block-actions">
        <Button type="submit" disabled={working}>저장</Button>
        <Button type="button" variant="outline" onClick={() => setEdit(undefined)}>닫기</Button>
        <Button type="button" variant="destructive" disabled={working} onClick={() => {
          if (!window.confirm("이 공유 링크를 닫으시겠습니까? 기존에 가져간 캔버스는 계속 열립니다.")) return;
          void action(async () => {
            await stopShare(edit);
            onOwner(edit.id, null);
            setEdit(undefined);
          });
        }}>공유 중지</Button>
      </div>
    </form>}
  </section>;
}

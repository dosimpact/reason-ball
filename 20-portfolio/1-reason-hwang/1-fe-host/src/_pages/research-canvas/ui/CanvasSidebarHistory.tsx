import { LoaderCircle } from "lucide-react";
import { useEffect, useRef } from "react";
import { SidebarGroup, SidebarGroupLabel, SidebarMenu, SidebarMenuButton, SidebarMenuItem, useSidebar } from "@/shared/ui/sidebar";
import type { CanvasSummary } from "../model/storage";

export function CanvasSidebarHistory({ items, current, disabled, loading, failed, hasMore, onMore, onOpen }: {
  items: CanvasSummary[];
  current?: string;
  disabled: boolean;
  loading: boolean;
  failed: boolean;
  hasMore: boolean;
  onMore: () => void;
  onOpen: (item: CanvasSummary) => void;
}) {
  const more = useRef<HTMLButtonElement>(null);
  const { isMobile, setOpenMobile } = useSidebar();

  useEffect(() => {
    const button = more.current;
    if (!button || failed || loading || !hasMore || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) onMore();
    }, { root: button.closest('[data-sidebar="content"]'), rootMargin: "0px 0px 80px" });
    observer.observe(button);
    return () => observer.disconnect();
  }, [failed, loading, hasMore, onMore]);

  return <section aria-label="대화 기록">
    <SidebarGroup>
      <SidebarGroupLabel>대화 기록</SidebarGroupLabel>
      <SidebarMenu>
        {items.map(item => {
          const active = current === item.threadId;
          return <SidebarMenuItem key={item.threadId}>
            <SidebarMenuButton title={item.title} isActive={active} aria-current={active || undefined}
              disabled={disabled} onClick={() => {
                if (!active) onOpen(item);
                if (isMobile) setOpenMobile(false);
              }}>
              <span>{item.title}</span>
            </SidebarMenuButton>
          </SidebarMenuItem>;
        })}
      </SidebarMenu>
      {failed && <p role="alert" className="p-2 text-xs">대화 기록을 불러오지 못했습니다.</p>}
      {!items.length && !loading && !failed && <p className="p-2 text-xs text-muted-foreground">아직 대화 기록이 없습니다.</p>}
      {(hasMore || loading || failed) && <SidebarMenuButton ref={more} disabled={loading} onClick={onMore} className="text-muted-foreground">
        {loading ? "불러오는 중…" : failed ? "다시 시도" : "대화 기록 더 보기"}
      </SidebarMenuButton>}
    </SidebarGroup>
  </section>;
}

export function CanvasOpening() {
  return <div className="grid min-h-svh place-items-center">
    <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
      <LoaderCircle size={18} aria-hidden="true" className="animate-spin motion-reduce:animate-none" />
      대화를 불러오는 중…
    </p>
  </div>;
}

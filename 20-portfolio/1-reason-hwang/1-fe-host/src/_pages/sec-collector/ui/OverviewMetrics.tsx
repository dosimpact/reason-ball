import { useId, useRef, useState, type ReactNode } from "react";
import { Info } from "lucide-react";
import { Button } from "@/shared/ui/button";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/shared/ui/tooltip";
import { formatContentRate } from "../model/formatContentRate";
import type { Overview } from "../model/types";

function MetricCard({ label, value, description, children }: { label: string; value?: number; description: string; children?: ReactNode }) {
  const triggerId = useId();
  const descriptionId = `${triggerId}-description`;
  const [open, setOpen] = useState(false);
  const wasOpenOnTouch = useRef(false);

  return (
    <div className="rounded-xl border bg-card p-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">{label}</p>
        <Tooltip open={open} onOpenChange={setOpen} triggerId={triggerId}>
          <TooltipTrigger
            id={triggerId}
            closeOnClick={false}
            aria-label={`${label} 집계 기준`}
            aria-describedby={open ? descriptionId : undefined}
            onPointerDown={event => { wasOpenOnTouch.current = event.pointerType === "touch" && open; }}
            onClick={() => {
              setOpen(!wasOpenOnTouch.current);
              wasOpenOnTouch.current = false;
            }}
            render={<Button variant="ghost" size="icon-lg" className="-mr-1 text-muted-foreground" />}
          >
            <Info aria-hidden="true" />
          </TooltipTrigger>
          <TooltipContent
            id={descriptionId}
            role="tooltip"
            className="max-w-[min(20rem,calc(100vw-2rem))] leading-relaxed"
            side="bottom"
          >
            {description}
          </TooltipContent>
        </Tooltip>
      </div>
      <p className="mt-1 text-3xl font-semibold">{value?.toLocaleString() ?? "—"}</p>
      {children}
    </div>
  );
}

function CoveragePie({ total, content }: { total: number; content: number }) {
  if (total === 0) return <p className="mt-2 text-sm text-muted-foreground">수집 대상 없음</p>;
  const rate = formatContentRate(total, content);
  const missing = (total - content).toLocaleString("ko-KR");
  return (
    <div className="mt-3 flex items-center gap-3">
      <div
        role="img"
        aria-label={`원문 보유율 ${rate}, 대상 ${total.toLocaleString("ko-KR")}건 중 보유 ${content.toLocaleString("ko-KR")}건, 미보유 ${missing}건`}
        className="size-12 shrink-0 rounded-full ring-1 ring-inset ring-border"
        style={{ background: `conic-gradient(var(--chart-1) ${(content / total) * 100}%, var(--muted) 0)` }}
      />
      <div className="text-sm tabular-nums">
        <p className="font-medium text-chart-1">원문 보유 {rate}</p>
        <p className="text-muted-foreground">미보유 {missing}건</p>
      </div>
    </div>
  );
}

export function OverviewMetrics({ overview }: { overview?: Overview }) {
  const formTypes = overview?.collectorFilings?.formTypes.join(", ");
  const formScope = formTypes ? `수집 지원 양식(${formTypes})` : "수집 지원 양식";

  return (
    <section aria-label="수집 현황" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <TooltipProvider>
        <MetricCard
          label="전체 기업"
          value={overview?.companies}
          description="저장된 전체 기업 수입니다."
        />
        <MetricCard
          label="티커 보유 기업"
          value={overview?.tickerCompanies}
          description="저장된 기업 중 티커가 등록되어 있고 공백만으로 이루어지지 않은 기업 수입니다."
        />
        <MetricCard
          label="수집 대상 공시"
          value={overview?.collectorFilings?.total}
          description={`티커 보유 기업의 ${formScope} 중 메타데이터가 저장된 전체 공시 수입니다. 제출일과 원문 보유 여부에 관계없이 집계합니다.`}
        />
        <MetricCard
          label="수집 대상 중 원문 보유 공시"
          value={overview?.collectorFilings?.content}
          description={`티커 보유 기업의 ${formScope} 중 비어 있지 않은 원문이 저장된 공시 수입니다. 제출일에 관계없이 집계합니다.`}
        >
          {overview?.collectorFilings && <CoveragePie {...overview.collectorFilings} />}
        </MetricCard>
      </TooltipProvider>
    </section>
  );
}

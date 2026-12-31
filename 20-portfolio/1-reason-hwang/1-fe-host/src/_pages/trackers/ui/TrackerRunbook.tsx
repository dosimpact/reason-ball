"use client";

import type { TrackerProjectDetail } from "../api/contracts";

export function TrackerRunbook({ detail }: { detail: TrackerProjectDetail }) {
  const limits = detail.meta.runbook?.limits ?? [];
  const guides = detail.meta.runbook?.manualGuide ?? [];
  const refs = detail.meta.references ?? [];

  return (
    <div className="flex flex-col gap-4">
      <section className="rounded-lg border border-border bg-card p-4 text-sm">
        <h3 className="text-base font-semibold">읽기 안내 및 스냅샷 원칙</h3>
        <ul className="mt-2 list-disc space-y-1.5 pl-5 text-muted-foreground">
          <li>이 화면은 승인·게시된 읽기 전용 스냅샷만 표시하며 브라우저 요청으로 외부 API 수집을 시작하지 않습니다.</li>
          <li>한 화면 조회는 시작 시점의 동일한 <code>snapshotId</code>로 묶어 서로 다른 버전의 수치가 섞이지 않도록 합니다.</li>
          <li>실제 수집 시점의 점수 스냅샷과 과거 자료로 재계산한 참고 시계열은 별도 계열로 표시합니다.</li>
          <li>미확인·결측 값은 0으로 대체하거나 가중치를 재배분하지 않고 그대로 비워 둡니다.</li>
          <li>정보 제공용 분석 지표이며 투자 조언이 아닙니다.</li>
        </ul>
      </section>

      {guides.length > 0 && (
        <section className="rounded-lg border border-border bg-card p-4 text-sm">
          <h3 className="text-base font-semibold">지표 해석 가이드</h3>
          <ul className="mt-2 list-disc space-y-1.5 pl-5 text-muted-foreground">
            {guides.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </section>
      )}

      {limits.length > 0 && (
        <section className="rounded-lg border border-border bg-card p-4 text-sm">
          <h3 className="text-base font-semibold">한계 및 유의사항</h3>
          <ul className="mt-2 list-disc space-y-1.5 pl-5 text-muted-foreground">
            {limits.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </section>
      )}

      {refs.length > 0 && (
        <section className="rounded-lg border border-border bg-card p-4 text-sm">
          <h3 className="text-base font-semibold">공식 참고 자료</h3>
          <ul className="mt-2 space-y-1">
            {refs.map(ref => (
              <li key={ref.url}>
                <a href={ref.url} target="_blank" rel="noreferrer" className="text-primary hover:underline">
                  {ref.title} ↗
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

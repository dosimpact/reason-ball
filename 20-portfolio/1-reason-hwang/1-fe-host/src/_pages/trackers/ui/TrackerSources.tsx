"use client";

import { useMemo, useState } from "react";
import type { TrackerProjectDetail, TrackerSeriesResponse } from "../api/contracts";
import { stripMidnight } from "../model/format";

type FilterGroup = "all" | "leading" | "coincident" | "lagging" | "structural" | "target";

const GROUP_LABELS: Record<FilterGroup, string> = {
  all: "전체",
  leading: "선행",
  coincident: "동행",
  lagging: "후행",
  structural: "초장기",
  target: "타깃",
};

type UnifiedRow = {
  key: string;
  label: string;
  source: string;
  url?: string;
  frequency: string;
  unit: string;
  group: FilterGroup;
  timingLabel: string;
  releaseLag: string;
  value?: number | null;
  period?: string | null;
  stale?: boolean;
  error?: string;
  hasHistory: boolean;
  order: number;
};

export function TrackerSources({
  detail,
  series,
  onSelectSeries,
}: {
  detail: TrackerProjectDetail;
  series: TrackerSeriesResponse | null;
  onSelectSeries: (key: string) => void;
}) {
  const [groupFilter, setGroupFilter] = useState<FilterGroup>("all");

  const rows = useMemo<UnifiedRow[]>(() => {
    const seriesMap = series?.series ?? {};
    const errors = { ...(detail.status.errors ?? {}), ...(series?.errors ?? {}) };
    const indicators = detail.sources?.indicators ?? [];
    const seen = new Set<string>();
    const list: UnifiedRow[] = [];

    if (detail.mode === "gold-legacy") {
      seen.add("gold_spot");
      list.push({
        key: "gold_spot",
        label: "실시간 금 현물 호가",
        source: "XAUS Spot",
        url: "https://xaus.com/api/v1/spot",
        frequency: "스냅샷",
        unit: "USD/oz",
        group: "target",
        timingLabel: "타깃 · 결과",
        releaseLag: "실제 수집 시각 표시",
        value: detail.status.spot?.price ?? null,
        period: detail.status.spot?.price_as_of ?? detail.status.spot?.fetched_at ?? null,
        error: detail.status.spot?.error,
        hasHistory: false,
        order: 16,
      });
    }

    for (const meta of indicators) {
      seen.add(meta.key);
      const s = seriesMap[meta.key];
      const last = s?.points?.at(-1);
      const grp = (meta.group ?? "coincident") as FilterGroup;
      list.push({
        key: meta.key,
        label: meta.name,
        source: s?.source ?? meta.source ?? meta.key,
        url: meta.url,
        frequency: s?.frequency ?? meta.frequency ?? "—",
        unit: s?.unit ?? meta.unit ?? "",
        group: grp in GROUP_LABELS ? grp : "coincident",
        timingLabel: meta.timingLabel || GROUP_LABELS[grp] || grp,
        releaseLag: meta.releaseLag || "—",
        value: last?.value ?? meta.latestValue ?? null,
        period: last?.time ?? meta.latestObservation ?? null,
        stale: s?.stale,
        error: errors[meta.key],
        hasHistory: Boolean(s?.points?.length),
        order: meta.order ?? 99,
      });
    }

    for (const [key, s] of Object.entries(seriesMap)) {
      if (seen.has(key)) continue;
      const last = s.points?.at(-1);
      list.push({
        key,
        label: detail.status.context?.source_names?.[key] ?? key,
        source: s.source ?? key,
        frequency: s.frequency ?? "—",
        unit: s.unit ?? "",
        group: "coincident",
        timingLabel: "동행",
        releaseLag: "—",
        value: last?.value ?? null,
        period: last?.time ?? null,
        stale: s.stale,
        error: errors[key],
        hasHistory: Boolean(s.points?.length),
        order: 100,
      });
    }

    return list.sort((a, b) => a.order - b.order);
  }, [detail, series]);

  const counts = useMemo(() => {
    const map: Record<FilterGroup, number> = {
      all: rows.length,
      leading: 0,
      coincident: 0,
      lagging: 0,
      structural: 0,
      target: 0,
    };
    for (const row of rows) map[row.group] += 1;
    return map;
  }, [rows]);

  const filtered = useMemo(
    () => (groupFilter === "all" ? rows : rows.filter(row => row.group === groupFilter)),
    [rows, groupFilter],
  );

  return (
    <section className="rounded-lg border border-border bg-card p-4" data-testid="sources-section">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-base font-semibold">데이터 출처 및 최신 관측</h3>
          <p className="text-xs text-muted-foreground">
            스냅샷: {detail.snapshotId} · 생성 시각: {stripMidnight(detail.status.generated_at)}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="출처 시기 필터">
          {(Object.keys(GROUP_LABELS) as FilterGroup[])
            .filter(grp => grp === "all" || counts[grp] > 0)
            .map(grp => (
              <button
                key={grp}
                type="button"
                data-filter-group={grp}
                aria-pressed={groupFilter === grp}
                onClick={() => setGroupFilter(grp)}
                className={`rounded-md border px-2.5 py-1 text-xs font-medium ${
                  groupFilter === grp
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border bg-background hover:bg-muted"
                }`}
              >
                {GROUP_LABELS[grp]} ({counts[grp]})
              </button>
            ))}
        </div>
      </div>

      {!filtered.length ? (
        <p className="text-sm text-muted-foreground">선택한 분류의 지표 출처가 없습니다.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[700px] border-collapse text-sm" data-testid="sources-table">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="py-2 pr-3">지표</th>
                <th className="py-2 pr-3">시기 구분</th>
                <th className="py-2 pr-3">출처</th>
                <th className="py-2 pr-3">주기</th>
                <th className="py-2 pr-3">최신값</th>
                <th className="py-2 pr-3">관측일</th>
                <th className="py-2 pr-3">상태</th>
                <th className="py-2">상세</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map(row => (
                <tr key={row.key} className="border-b border-border/60 align-top">
                  <td className="py-2 pr-3 font-medium">
                    {row.label}
                    <div className="text-[11px] text-muted-foreground">{row.key}</div>
                  </td>
                  <td className="py-2 pr-3 text-xs text-muted-foreground">
                    <div>{row.timingLabel}</div>
                    <div>지연: {row.releaseLag}</div>
                  </td>
                  <td className="py-2 pr-3 text-xs text-muted-foreground">
                    {row.url ? (
                      <a href={row.url} target="_blank" rel="noreferrer" className="text-primary hover:underline">
                        {row.source} ↗
                      </a>
                    ) : (
                      row.source
                    )}
                  </td>
                  <td className="py-2 pr-3 text-xs">{row.frequency}</td>
                  <td className="py-2 pr-3 tabular-nums">
                    {row.value !== null && row.value !== undefined
                      ? `${row.value.toLocaleString("ko-KR", { maximumFractionDigits: 3 })} ${row.unit}`
                      : "미확인"}
                  </td>
                  <td className="py-2 pr-3 text-xs tabular-nums">{stripMidnight(row.period)}</td>
                  <td className="py-2 pr-3">
                    {row.error ? (
                      <span className="rounded bg-destructive/15 px-1.5 py-0.5 text-xs text-destructive">
                        수집 오류
                      </span>
                    ) : row.stale ? (
                      <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-xs text-amber-700 dark:text-amber-300">
                        이전값 유지
                      </span>
                    ) : row.value !== null && row.value !== undefined ? (
                      <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-xs text-emerald-700 dark:text-emerald-300">
                        정상
                      </span>
                    ) : (
                      <span className="rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">
                        미확인
                      </span>
                    )}
                  </td>
                  <td className="py-2">
                    {row.hasHistory ? (
                      <button
                        type="button"
                        onClick={() => onSelectSeries(row.key)}
                        className="text-xs font-medium text-primary hover:underline"
                      >
                        시계열 보기
                      </button>
                    ) : (
                      <span className="text-xs text-muted-foreground">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

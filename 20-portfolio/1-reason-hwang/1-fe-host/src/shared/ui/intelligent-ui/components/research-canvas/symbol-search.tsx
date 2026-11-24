"use client";

import { defineComponent, reactive, useStateField } from "@openuidev/react-lang";
import { createContext, useContext, useEffect, useId, useState } from "react";
import { z } from "zod/v4";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Label } from "@/shared/ui/label";

const symbolSchema = z.object({ ticker: z.string().min(1), name: z.string().min(1) });
type SymbolResult = z.infer<typeof symbolSchema>;
export type ResearchCanvasSymbolConnection = {
  ticker: string;
  onTickerChange: (ticker: string) => void;
  locked: boolean;
  search?: (query: string, signal: AbortSignal) => Promise<SymbolResult[]>;
};

export const ResearchCanvasSymbolContext = createContext<ResearchCanvasSymbolConnection | null>(null);

export const SymbolSearch = defineComponent({
  name: "SymbolSearch",
  props: z.object({ value: reactive(z.string()), symbols: z.array(symbolSchema).max(150), label: z.string().optional() }),
  description: "Search a supplied list of company/ticker pairs and commit a selection. Research Canvas can supply live search and synchronize the selected ticker across panels. Bind its value and use that same reactive variable in nearby data queries.",
  component: function SymbolSearchView({ props, statementId }) {
    const connection = useContext(ResearchCanvasSymbolContext);
    const id = useId();
    const label = props.label || "종목 검색";
    const field = useStateField(statementId || label, props.value);
    const [draft, setDraft] = useState("");
    const [lookup, setLookup] = useState<{ query: string; results: SymbolResult[]; failed: boolean } | null>(null);
    const symbol = connection?.ticker || field.value;
    const search = connection?.search;
    const locked = connection?.locked ?? false;
    const tickerAtMount = connection?.ticker;
    const query = draft.trim().toLocaleLowerCase();
    const localMatches = props.symbols.filter(item => `${item.ticker} ${item.name}`.toLocaleLowerCase().includes(query));
    const remoteMatches = lookup?.query === query ? lookup.results : [];
    const candidates = [...new Map([...localMatches, ...remoteMatches].map(item => [item.ticker, item])).values()].slice(0, 8);

    // Push Research Canvas selection into this Renderer's binding as well.
    const setValue = field.setValue;
    useEffect(() => {
      if (tickerAtMount && tickerAtMount !== field.value) setValue(tickerAtMount);
    }, [field.value, setValue, tickerAtMount]);

    useEffect(() => {
      if (!query || !search || locked) return;
      const controller = new AbortController();
      const timer = setTimeout(() => {
        void search(query, controller.signal).then(
          results => { if (!controller.signal.aborted) setLookup({ query, results, failed: false }); },
          () => { if (!controller.signal.aborted) setLookup({ query, results: [], failed: true }); },
        );
      }, 250);
      return () => { clearTimeout(timer); controller.abort(); };
    }, [locked, query, search]);

    function select(ticker: string) {
      if (locked) return;
      setValue(ticker);
      connection?.onTickerChange(ticker);
      setDraft("");
      setLookup(null);
    }

    return <div className="iui-research-canvas-symbol">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} value={draft} placeholder="기업명 또는 티커" autoComplete="off" disabled={locked}
        onChange={event => { setDraft(event.target.value); setLookup(null); }} onKeyDown={event => {
          if (event.key === "Escape") setDraft("");
          if (event.key === "Enter") {
            const exact = candidates.find(item => item.ticker.toLocaleLowerCase() === query);
            const result = exact ?? (candidates.length === 1 ? candidates[0] : undefined);
            if (query && result) { event.preventDefault(); select(result.ticker); }
          }
        }} />
      <p aria-live="polite">선택 종목 <strong>{symbol || "없음"}</strong></p>
      {query && !locked && (candidates.length ? <ul aria-label="검색 결과">
        {candidates.map(item => <li key={item.ticker}><Button type="button" variant="outline" size="sm" onClick={() => select(item.ticker)}>
          {item.ticker} · {item.name}
        </Button></li>)}
      </ul> : <p role="status">{search && lookup?.query !== query ? "검색 중…" : lookup?.failed ? "종목 검색에 실패했습니다." : "일치하는 종목이 없습니다."}</p>)}
    </div>;
  },
});

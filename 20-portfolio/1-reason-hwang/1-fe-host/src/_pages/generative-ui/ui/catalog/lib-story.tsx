"use client";
import { createLibrary, Renderer, type ActionEvent, type OpenUIError } from "@openuidev/react-lang";
import { ArrowUpRight, Moon, Search, Sun, X } from "lucide-react";
import { useHostTheme } from "@/shared/lib/theme";
import { Alert } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { runLibraryAction, webUrl, Col, library, listFunctions, numberFunctions, textFunctions, colorFunctions, dateFunctions, dataFunctions } from "@/shared/ui/intelligent-ui";
import { researchCanvasExamples } from "@/shared/ui/intelligent-ui-data";
import { Label } from "@/shared/ui/label";
import { Textarea } from "@/shared/ui/textarea";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import libraryStories from "./stories.json";
import { financialStories, financialBlockStories } from "./financial-stories";
import { financialSeriesStories } from "./financial-series-stories";
import builtinStories from "./builtins.json";
import { createBuiltinDemoTools } from "./builtin-tools";
import "./lib-story.css";

const researchCanvasStories = researchCanvasExamples.map(example => ({
  id: example.id, name: example.title, category: "research-canvas", signature: example.signature,
  description: example.note, note: "화면 확인용 가상 데이터입니다.",
  examples: [{ title: example.title, code: example.code }],
}));
const stories = [...libraryStories.map(story => ["FinancialChart", "FinancialChartPlot", "FinancialChartSummary", "FinancialChartMetadata", "QueryPanel"].includes(story.name) ? { ...story, category: "financial" } : story), ...builtinStories, ...financialStories, ...financialBlockStories, ...financialSeriesStories, ...researchCanvasStories];
type Story = (typeof stories)[number];
const colOnlyLibrary = createLibrary({ root: "Col", components: [Col] });
const categories = ["components", "financial", "research-canvas", "functions", "actions", "builtins"];
const componentGroupLabels: Record<string, string> = {
  Layout: "레이아웃", Text: "텍스트·문서", Inputs: "입력·폼",
  "Media and data": "미디어·데이터", Play: "학습·피드백", Drawing: "도형·HTML",
};
const navigationGroups: Record<string, { label: string; names: string[] }[]> = {
  components: (library.componentGroups ?? []).map(group => ({ label: componentGroupLabels[group.name] ?? group.name, names: group.components })),
  "research-canvas": [
    { label: "리서치 캔버스 블록", names: researchCanvasStories.filter(story => !["research-canvas-sec", "research-canvas-fred"].includes(story.id)).map(story => story.name) },
    { label: "데이터 연결", names: researchCanvasStories.filter(story => ["research-canvas-sec", "research-canvas-fred"].includes(story.id)).map(story => story.name) },
  ],
  financial: [
    { label: "기본 차트 유형", names: financialSeriesStories.filter(story => story.group === "types").map(story => story.name) },
    { label: "축·마커·기준선", names: financialSeriesStories.filter(story => story.group === "options").map(story => story.name) },
    { label: "시리즈 조합", names: financialSeriesStories.filter(story => story.group === "compositions").map(story => story.name) },
    { label: "금융 컴포넌트", names: ["FinancialSeriesChart", "QueryPanel", "FinancialChart", "FinancialChartPlot", "FinancialChartSummary", "FinancialChartMetadata", "IndicatorControls"] },
    { label: "금융 차트 쇼케이스", names: financialStories.filter(story => story.name !== "IndicatorControls").map(story => story.name) },
  ],
  functions: [
    { label: "목록", names: listFunctions.map(fn => fn.name) },
    { label: "수치 계산", names: numberFunctions.map(fn => fn.name) },
    { label: "문자열", names: textFunctions.map(fn => fn.name) },
    { label: "색상", names: colorFunctions.map(fn => fn.name) },
    { label: "날짜", names: dateFunctions.map(fn => fn.name) },
    { label: "데이터 가공", names: dataFunctions.map(fn => fn.name) },
  ],
  actions: [{ label: "브라우저 동작", names: ["CopyToClipboard"] }],
  builtins: [
    { label: "값 계산", names: builtinStories.filter(story => story.description.startsWith("값 계산")).map(story => story.name) },
    { label: "이벤트·상태", names: builtinStories.filter(story => story.description.startsWith("이벤트 액션")).map(story => story.name) },
    { label: "도구 예약 구문", names: ["Query", "Mutation"] },
  ],
};

function StoryRenderer({ code, isolated, onAction, onError }: {
  code: string; isolated: boolean; onAction: (event: ActionEvent) => void; onError: (errors: OpenUIError[]) => void;
}) {
  const [tools] = useState(createBuiltinDemoTools);
  return <Renderer response={code} library={isolated ? colOnlyLibrary : library} isStreaming={false} onAction={onAction} onError={onError} toolProvider={tools} />;
}
function StoryExample({ example, item, onAction }: {
  example: Story["examples"][number]; item: Story; onAction: (event: ActionEvent) => void;
}) {
  const id = useId();
  const [draft, setDraft] = useState(example.code);
  const [code, setCode] = useState(example.code);
  const [revision, setRevision] = useState(0);
  const [errors, setErrors] = useState<OpenUIError[]>([]);
  const onError = useCallback((next: OpenUIError[]) => setErrors(next), []);
  const widePreview = item.category === "financial" || item.category === "research-canvas" || item.name === "Chart";

  function apply(next: string) {
    setCode(next);
    setErrors([]);
    setRevision(value => value + 1);
  }

  return <section className="story-example" aria-labelledby={`${id}-title`}>
    <header className="story-example-header"><h3 id={`${id}-title`}>{example.title}</h3></header>
    <div className="story-example-grid" data-wide-preview={widePreview || undefined}>
      <div className="story-render">
        <p className="story-pane-label" id={`${id}-preview`}>렌더링 결과</p>
        <div className="story-preview" role="group" aria-labelledby={`${id}-preview`}>
          <StoryRenderer key={revision} code={code} isolated={item.name === "Col" && item.category === "components"} onAction={onAction} onError={onError} />
          {errors.length > 0 && <Alert variant="destructive" className="mt-3 wrap-anywhere">
            <ul className="list-disc ps-4">{errors.map((error, index) => <li key={index}>{error.message}</li>)}</ul>
          </Alert>}
        </div>
      </div>
      <div className="story-code">
        <Label htmlFor={`${id}-source`} className="story-pane-label">OpenUI Lang</Label>
        <Textarea id={`${id}-source`} aria-label={`${item.name} ${example.title} 코드`} spellCheck={false} rows={8}
          className="story-code-editor" value={draft} onChange={event => setDraft(event.target.value)} />
        <div className="story-code-actions">
          <Button type="button" size="lg" onClick={() => apply(draft)}>코드 적용</Button>
          <Button type="button" size="lg" variant="outline" onClick={() => { setDraft(example.code); apply(example.code); }}>초기화</Button>
        </div>
      </div>
    </div>
  </section>;
}
export function LibStory({ theme }: { theme?: "light" | "dark" }) {
  const { mode } = useHostTheme();
  const effectiveTheme = theme ?? mode;
  const nextTheme = effectiveTheme === "light" ? "dark" : "light";
  const ThemeIcon = nextTheme === "dark" ? Moon : Sun;
  const [selectedId, setSelectedId] = useState(stories[0].id);
  const [query, setQuery] = useState("");
  const searchInput = useRef<HTMLInputElement>(null);
  const [category, setCategory] = useState("components");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    const sync = () => {
      const story = stories.find(item => `#${item.id}` === window.location.hash || `#${item.name.toLowerCase()}` === window.location.hash);
      if (story) { setSelectedId(story.id); setCategory(story.category); }
    };
    sync(); window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const selected = stories.find(story => story.id === selectedId) ?? stories[0];
  const searchTerm = query.trim().toLowerCase();
  const filtered = stories.filter(story => story.category === category && `${story.name} ${story.description} ${story.signature} ${story.id}`.toLowerCase().includes(searchTerm));
  const configuredGroups = navigationGroups[category] ?? [];
  const groupedNames = new Set(configuredGroups.flatMap(group => group.names));
  const groups = [...configuredGroups, { label: "기타", names: filtered.filter(story => !groupedNames.has(story.name)).map(story => story.name) }]
    .map(group => ({ ...group, items: filtered.filter(story => group.names.includes(story.name)) }))
    .filter(group => group.items.length > 0);
  const onAction = useCallback((event: ActionEvent) => {
    const custom = runLibraryAction(event);
    if (custom) { void custom.then(ok => setNotice(ok ? "클립보드에 복사했습니다." : "복사하지 못했습니다. 권한과 포커스를 확인하세요.")); return; }
    if (event.type === "open_url") {
      const url = webUrl(String(event.params?.url ?? ""));
      if (url) window.open(url, "_blank", "noopener,noreferrer");
      return;
    }
    setNotice(`이벤트: ${event.type} · ${event.humanFriendlyMessage || ""} · 맥락 ${JSON.stringify(event.params?.context ?? null)} · 폼 ${JSON.stringify(event.formState ?? {})} (모델 호출 없음)`);
  }, []);
  return <div className={`lib-story ${theme ?? ""}`} data-theme={theme} data-openui-theme={theme}>
    <header className="story-top">
      <a className="story-brand" href="/open-ui/catalog">OpenUI Lib Story</a>
      <nav aria-label="페이지와 테마">
        <Button variant="ghost" size="lg" nativeButton={false} render={<a href="/open-ui" />}>Generative UI <ArrowUpRight aria-hidden="true" /></Button>
        <Button variant="outline" size="icon-lg" nativeButton={false}
          aria-label={`카탈로그 ${nextTheme === "dark" ? "어두운" : "밝은"} 테마`}
          render={<a href={`?theme=${nextTheme}#${selected.id}`} />}><ThemeIcon aria-hidden="true" /></Button>
      </nav>
    </header>
    <div className="story-layout"><aside className="story-sidebar">
      <h1>Library Explorer</h1>
      <div className="story-search">
        <Label htmlFor="catalog-search">항목 검색</Label>
        <div className="relative">
          <Search className="pointer-events-none absolute start-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input id="catalog-search" ref={searchInput} type="search" className="h-9 ps-8" value={query}
            onChange={event => setQuery(event.target.value)} placeholder="선택한 종류에서 검색" />
        </div>
      </div>
      <div className="story-tabs" role="group" aria-label="라이브러리 종류">{categories.map(id => <Button key={id} type="button" size="lg"
        variant={category === id ? "secondary" : "ghost"} aria-pressed={category === id}
        onClick={() => { setCategory(id); setQuery(""); if (id === "research-canvas" && selected.category !== "research-canvas") window.location.hash = researchCanvasStories[0].id; }}>
        {id === "builtins" ? "builtins · 내장" : id === "financial" ? "financial · 금융" : id === "research-canvas" ? "리서치 캔버스" : id} <small>{stories.filter(story => story.category === id).length}</small>
      </Button>)}</div>
      <nav className="story-index" aria-label="라이브러리 항목">{groups.map(group => <section className="story-nav-group" key={group.label} aria-label={group.label}>
        <h2 className="story-nav-heading">{group.label}</h2>
        <ul className="story-nav-items">{group.items.map(story => <li key={story.id}><a href={`#${story.id}`} aria-current={selected.id === story.id ? "page" : undefined}>
          <span>{story.name}</span><small>{story.examples.length}</small>
        </a></li>)}</ul>
      </section>)}</nav>
      {filtered.length === 0 && <div className="story-empty">
        <p role="status">선택한 종류에 일치하는 항목이 없습니다.</p>
        <Button type="button" variant="outline" size="lg" onClick={() => { setQuery(""); searchInput.current?.focus(); }}>검색어 지우기</Button>
      </div>}
    </aside><main className="story-main" id={selected.id}>
      <div className="story-heading">
        <h2>{selected.name}</h2>
        <p>{selected.description || "등록된 UI 컴포넌트의 개별 사용 예시입니다."}</p>
        <code>{selected.signature}</code>
        {selected.note && <p className="story-note">{selected.note}</p>}
      </div>
      {(selected.category === "functions" || selected.category === "builtins") && <nav className="story-related" aria-label="관련 내장 기능">내장 기능 바로가기: <a href="#builtins-set">Set · 상태 변경</a> · <a href="#builtins-reset">Reset · 초기화</a> · <a href="#builtins-action">Action · 순서 실행</a> · <a href="#builtins-each">Each · 반복</a></nav>}
      {"expected" in selected && typeof selected.expected === "string" && <p className="story-note">기대 결과: {selected.expected}</p>}
      <div className="story-examples" key={selected.id}>{selected.examples.map((example, index) => <StoryExample key={index} example={example} item={selected} onAction={onAction} />)}</div>
    </main></div>
    {notice && <Alert role="status" className="story-notice">
      <p>{notice}</p>
      <Button type="button" variant="ghost" size="icon" aria-label="알림 닫기" onClick={() => setNotice("")}><X aria-hidden="true" /></Button>
    </Alert>}
  </div>;
}

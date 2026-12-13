"use client";
import { createLibrary, Renderer, type ActionEvent, type OpenUIError } from "@openuidev/react-lang";
import { ArrowUpRight, GripVertical, Moon, PackageOpen, Search, Sun, X } from "lucide-react";
import { researchCanvasBlockComponents, researchCanvasDropContainers } from "@/shared/lib/research-canvas-components";
import { useHostTheme } from "@/shared/lib/theme";
import { Alert } from "@/shared/ui/alert";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { runLibraryAction, webUrl, Col, legacyFinancialLibrary, library, listFunctions, numberFunctions, textFunctions, colorFunctions, dateFunctions, dataFunctions } from "@/shared/ui/intelligent-ui";
import { canvasBlockExamples } from "../canvas-block-examples";
import { Label } from "@/shared/ui/label";
import { Textarea } from "@/shared/ui/textarea";
import { useCallback, useEffect, useRef, useState } from "react";
import libraryStories from "./stories.json";
import { canvasComponentStories, legacyCanvasComponentStories } from "./canvas-component-stories";
import { indicatorControlsStory } from "../financial-examples";
import { financialSeriesStory } from "./financial-series-stories";
import builtinStories from "./builtins.json";
import { createBuiltinDemoTools } from "./builtin-tools";
import "./lib-story.css";
import { ColorPalette, filterPalettes } from "./color-palette";

const researchCanvasStories = canvasBlockExamples.map(example => ({
  id: example.id, name: example.title, category: "canvas", signature: example.signature,
  description: example.note, note: "화면 확인용 가상 데이터입니다.",
  examples: [{ title: example.title, code: example.code }],
}));
const stories = [...libraryStories, ...builtinStories, indicatorControlsStory, financialSeriesStory, ...canvasComponentStories, ...legacyCanvasComponentStories, ...researchCanvasStories];
type Story = (typeof stories)[number];
const colOnlyLibrary = createLibrary({ root: "Col", components: [Col] });
const categories = ["all", "components", "canvas", "colors", "functions", "actions", "builtins"];
const componentGroupLabels: Record<string, string> = {
  Text: "텍스트·문서", Inputs: "입력·폼",
  "Media and data": "미디어·데이터", Play: "학습·피드백", Drawing: "도형·HTML",
};
const navigationGroups: Record<string, { label: string; names: string[] }[]> = {
  components: [
    { label: "레이아웃", names: [...researchCanvasDropContainers] },
    { label: "박스·카드", names: ["Box", "Card"] },
    { label: "캐러셀·팝오버", names: ["Carousel", "Popover"] },
    { label: "구분선·여백", names: ["Divider", "Spacer"] },
    ...(library.componentGroups ?? [])
      .filter(group => group.name !== "Layout")
      .map(group => ({ label: componentGroupLabels[group.name] ?? group.name, names: group.components })),
  ],
  canvas: [
    { label: "Canvas 컴포넌트", names: ["FinancialSeriesChart", "IndicatorControls", "FinancialChartPlot", ...canvasComponentStories.map(story => story.name)] },
    { label: "기존 저장본 호환", names: legacyCanvasComponentStories.map(story => story.name) },
    { label: "리서치 캔버스 블록", names: researchCanvasStories.map(story => story.name) },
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

function CanvasCapabilityBadges({ name, iconOnly = false }: { name: string; iconOnly?: boolean }) {
  if (!researchCanvasBlockComponents.has(name)) return null;
  const isDropContainer = researchCanvasDropContainers.has(name);
  if (iconOnly) return <>
    <GripVertical className="size-4 shrink-0" role="img" aria-label="독립 드래그">
      <title>독립 드래그</title>
    </GripVertical>
    {isDropContainer && <PackageOpen className="size-4 shrink-0" role="img" aria-label="드롭 컨테이너">
      <title>드롭 컨테이너</title>
    </PackageOpen>}
  </>;
  return <>
    <Badge variant="outline" className="story-drag-badge" title="캔버스에서 독립 블록으로 이동할 수 있습니다.">
      <GripVertical data-icon="inline-start" aria-hidden="true" />독립 드래그
    </Badge>
    {isDropContainer && <Badge variant="outline" className="story-container-badge"
      title="다른 블록을 내부에 놓을 수 있습니다.">
      <PackageOpen data-icon="inline-start" aria-hidden="true" />드롭 컨테이너
    </Badge>}
  </>;
}

function StoryRenderer({ code, previewLibrary, onAction, onError }: {
  code: string; previewLibrary: typeof library | typeof colOnlyLibrary; onAction: (event: ActionEvent) => void; onError: (errors: OpenUIError[]) => void;
}) {
  const [tools] = useState(createBuiltinDemoTools);
  return <Renderer response={code} library={previewLibrary} isStreaming={false} onAction={onAction} onError={onError} toolProvider={tools} />;
}
function StoryExample({ example, item, onAction }: {
  example: Story["examples"][number]; item: Story; onAction: (event: ActionEvent) => void;
}) {
  const [draft, setDraft] = useState(example.code);
  const [code, setCode] = useState(example.code);
  const [revision, setRevision] = useState(0);
  const [errors, setErrors] = useState<OpenUIError[]>([]);
  const onError = useCallback((next: OpenUIError[]) => setErrors(next), []);
  const previewLibrary = item.name === "Col" && item.category === "components" ? colOnlyLibrary
    : "legacyFinancial" in item && item.legacyFinancial ? legacyFinancialLibrary : library;

  function apply(next: string) {
    setCode(next);
    setErrors([]);
    setRevision(value => value + 1);
  }

  return <section className="story-example" aria-label={example.title}>
    <div className="story-preview" role="group" aria-label="렌더링 결과">
      <StoryRenderer key={revision} code={code} previewLibrary={previewLibrary} onAction={onAction} onError={onError} />
      {errors.length > 0 && <Alert variant="destructive" className="mt-3 wrap-anywhere">
        <ul className="list-disc ps-4">{errors.map((error, index) => <li key={index}>{error.message}</li>)}</ul>
      </Alert>}
    </div>
    <details className="story-code">
      <summary>OpenUI Lang 코드</summary>
      {"description" in example && typeof example.description === "string" && <p className="story-note">{example.description}</p>}
      <Textarea aria-label={`${item.name} ${example.title} 코드`} spellCheck={false} rows={8}
        className="story-code-editor" value={draft} onChange={event => setDraft(event.target.value)} />
      <div className="story-code-actions">
        <Button type="button" onClick={() => apply(draft)}>코드 적용</Button>
        <Button type="button" variant="outline" onClick={() => { setDraft(example.code); apply(example.code); }}>초기화</Button>
      </div>
    </details>
  </section>;
}
export function LibStory({ theme }: { theme?: "light" | "dark" }) {
  const { mode } = useHostTheme();
  const effectiveTheme = theme ?? mode;
  const nextTheme = effectiveTheme === "light" ? "dark" : "light";
  const ThemeIcon = nextTheme === "dark" ? Moon : Sun;
  const [selectedId, setSelectedId] = useState("components-col");
  const [query, setQuery] = useState("");
  const searchInput = useRef<HTMLInputElement>(null);
  const [category, setCategory] = useState("all");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    const sync = () => {
      if (window.location.hash === "#colors") {
        setCategory("colors");
        setQuery("");
        return;
      }
      if (!window.location.hash) {
        setCategory("all");
        setSelectedId("components-col");
        return;
      }
      const story = stories.find(item => `#${item.id}` === window.location.hash || `#${item.name.toLowerCase()}` === window.location.hash);
      if (story) { setSelectedId(story.id); setCategory(story.category); }
    };
    sync(); window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const selected = stories.find(story => story.id === selectedId) ?? stories[0];
  const searchTerm = query.trim().toLowerCase();
  const showColors = category === "colors";
  const paletteGroups = showColors ? filterPalettes(searchTerm) : [];
  function selectCategory(id: string) {
    setQuery("");
    setCategory(id);
    if (id === "colors") {
      window.location.hash = "colors";
    } else if (id === "canvas" && selected.category !== "canvas") {
      window.location.hash = "components-financialchartplot";
    } else if (showColors) {
      window.history.replaceState(null, "", `#${selected.id}`);
    }
  }
  const filtered = stories.filter(story =>
    (category === "all" || story.category === category)
    && `${story.name} ${story.description} ${story.signature} ${story.id}`.toLowerCase().includes(searchTerm),
  );
  const configuredGroups = category === "all"
    ? Object.entries(navigationGroups).flatMap(([cat, list]) => list.map(group => ({ ...group, category: cat })))
    : (navigationGroups[category] ?? []).map(group => ({ ...group, category }));
  const groupedKeys = new Set(configuredGroups.flatMap(group => group.names.map(name => `${group.category}:${name}`)));
  const groups = [
    ...configuredGroups.map(group => ({
      key: `${group.category}-${group.label}`,
      label: group.label,
      items: filtered.filter(story => story.category === group.category && group.names.includes(story.name)),
    })),
    {
      key: `${category}-other`,
      label: "기타",
      items: filtered.filter(story => !groupedKeys.has(`${story.category}:${story.name}`)),
    },
  ].filter(group => group.items.length > 0);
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
      <a className="story-brand" href="/open-ui/catalog">OpenUI</a>
      <nav aria-label="페이지와 테마">
        <Button variant="ghost" size="lg" nativeButton={false} render={<a href="/open-ui" />}>Generative UI <ArrowUpRight aria-hidden="true" /></Button>
        <Button variant="outline" size="icon-lg" nativeButton={false}
          aria-label={`카탈로그 ${nextTheme === "dark" ? "어두운" : "밝은"} 테마`}
          render={<a href={`?theme=${nextTheme}#${showColors ? "colors" : selected.id}`} />}><ThemeIcon aria-hidden="true" /></Button>
      </nav>
    </header>
    <div className="story-layout"><aside className="story-sidebar">
      <h1>Library Explorer</h1>
      <div className="story-search">
        <Label className="sr-only" htmlFor="catalog-search">항목 검색</Label>
        <div className="relative">
          <Search className="pointer-events-none absolute start-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input id="catalog-search" ref={searchInput} type="search" className="h-9 ps-8" value={query}
            onChange={event => setQuery(event.target.value)} placeholder="항목 검색" />
        </div>
      </div>
      <div className="story-tabs" role="group" aria-label="라이브러리 종류">{categories.map(id => <Button key={id} type="button" size="sm"
        variant={category === id ? "secondary" : "ghost"} aria-pressed={category === id}
        onClick={() => selectCategory(id)}>
        {id === "colors" ? "Colors" : <>{id === "all" ? "전체" : id === "builtins" ? "builtins · 내장" : id === "canvas" ? "Canvas" : id} <small>{id === "all" ? stories.length : stories.filter(story => story.category === id).length}</small></>}
      </Button>)}</div>
      <nav className="story-index" aria-label="라이브러리 항목">{showColors ? <ul className="story-nav-items">
        {paletteGroups.map(({ title, colors }) => <li key={title}>
          <button type="button" onClick={() => document.getElementById(`palette-${title}`)?.scrollIntoView()}>
            {title}<small>{colors.length}</small>
          </button>
        </li>)}
      </ul> : groups.map(group => <section className="story-nav-group" key={group.key} aria-label={group.label}>
        <h2 className="story-nav-heading">{group.label}</h2>
        <ul className="story-nav-items">{group.items.map(story => <li key={story.id}><a href={`#${story.id}`} aria-current={selected.id === story.id ? "page" : undefined}>
          <span className="story-nav-label"><span>{story.name}</span><CanvasCapabilityBadges name={story.name} iconOnly /></span><small>{story.examples.length}</small>
        </a></li>)}</ul>
      </section>)}</nav>
      {(showColors ? !paletteGroups.length : !filtered.length) && <div className="story-empty">
        <p role="status">선택한 종류에 일치하는 항목이 없습니다.</p>
        {query && <Button type="button" variant="outline" size="lg" onClick={() => { setQuery(""); searchInput.current?.focus(); }}>검색어 지우기</Button>}
      </div>}
    </aside><main className="story-main" id={showColors ? "colors" : selected.id}>
      {showColors ? <ColorPalette groups={paletteGroups} theme={effectiveTheme} notify={setNotice} /> : <>
      <div className="story-heading">
        <div className="story-heading-title"><h2>{selected.name}</h2><CanvasCapabilityBadges name={selected.name} /></div>
        {selected.description && <p>{selected.description}</p>}
        <code>{selected.signature}</code>
        {selected.note && <p className="story-note">{selected.note}</p>}
      </div>
      {(selected.category === "functions" || selected.category === "builtins") && <nav className="story-related" aria-label="관련 내장 기능">내장 기능 바로가기: <a href="#builtins-set">Set · 상태 변경</a> · <a href="#builtins-reset">Reset · 초기화</a> · <a href="#builtins-action">Action · 순서 실행</a> · <a href="#builtins-each">Each · 반복</a></nav>}
      {"expected" in selected && typeof selected.expected === "string" && <p className="story-note">기대 결과: {selected.expected}</p>}
      <div className="story-examples" key={selected.id}>{selected.examples.map((example, index) => <StoryExample key={index} example={example} item={selected} onAction={onAction} />)}</div>
      </>}
    </main></div>
    {notice && <Alert role="status" className="story-notice">
      <p>{notice}</p>
      <Button type="button" variant="ghost" size="icon" aria-label="알림 닫기" onClick={() => setNotice("")}><X aria-hidden="true" /></Button>
    </Alert>}
  </div>;
}

"use client";

import "./gallery.css";

import { Renderer, type ActionEvent, type OpenUIError } from "@openuidev/react-lang";
import { useCallback, useEffect, useMemo, useState } from "react";
import { runLibraryAction, webUrl, library, svgPaletteExamples } from "@/shared/ui/intelligent-ui";
import { canvasBlockExamples } from "../canvas-block-examples";
import { financialShowcases } from "../financial-examples";
import { demoTools } from "./demo-data";
import { exampleDashboard, exampleShoppingList, exampleSteps, exampleTrip } from "./prompt-examples";
import { compositionPrograms } from "./composition-programs";
import { programs, type Program } from "./programs";
import { toolPrograms } from "./tool-programs";

// The prompt's worked examples, rendered so they are known to work
const promptExamples: Program[] = [
  ...svgPaletteExamples,
  { id: "example-list", title: "Prompt example: shopping list", note: "Example 1 of the working-tool prompt.", code: exampleShoppingList },
  { id: "example-trip", title: "Prompt example: a composed trip", note: "Example 2 of the prompt: composition with photos, rows and a form.", code: exampleTrip },
  { id: "example-steps", title: "Prompt example: steps with drawings", note: "Example 3 of the prompt: a drawing for each step, driven by $step.", code: exampleSteps },
  { id: "example-dashboard", title: "Prompt example: dashboard", note: "Example 4, shown when the demo data tools are in the prompt.", code: exampleDashboard },
];

const sections = [
  { title: "Financial chart showcases", programs: financialShowcases },
  { title: "Research Canvas", programs: canvasBlockExamples },
  { title: "Composition", programs: compositionPrograms },
  { title: "Working tools", programs: [...toolPrograms, ...promptExamples] },
  { title: "Components", programs },
];

function Example({ program, onAction }: { program: Program; onAction: (event: ActionEvent) => void }) {
  const [errors, setErrors] = useState<OpenUIError[]>([]);
  const onError = useCallback((list: OpenUIError[]) => {
    setErrors(list);
    if (list.length) console.error(`[gallery:${program.id}]`, list.map((e) => e.message).join("; "));
  }, [program.id]);
  return (
    <section className="gallery-example" id={program.id} aria-labelledby={`${program.id}-title`}>
      <header>
        <h2 id={`${program.id}-title`}>{program.title}</h2>
        <p>{program.note}</p>
      </header>
      <div className="gallery-preview">
        <Renderer response={program.code} library={library} isStreaming={false} onAction={onAction} onError={onError} toolProvider={demoTools} />
      </div>
      {errors.length > 0 && (
        <ul className="gallery-errors">
          {errors.map((e, i) => <li key={i}>{e.message}</li>)}
        </ul>
      )}
      <details className="gallery-source">
        <summary>OpenUI Lang</summary>
        <pre>{program.code}</pre>
      </details>
    </section>
  );
}

const findProgramById = (id: string) => {
  for (const section of sections) {
    const program = section.programs.find((p) => p.id === id);
    if (program) return { section, program };
  }
  return null;
};

const defaultProgramId = sections[0]?.programs[0]?.id ?? "";

function revealSelectedExample(button: HTMLButtonElement | null) {
  const list = button?.parentElement;
  if (!button || !list) return;

  const top = button.offsetTop;
  const bottom = top + button.offsetHeight;
  if (top < list.scrollTop) list.scrollTop = top;
  else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
}

export function Gallery({ theme }: { theme: "light" | "dark" }) {
  const [selectedId, setSelectedId] = useState(defaultProgramId);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const syncFromHash = () => {
      const hashId = window.location.hash.slice(1);
      if (hashId && findProgramById(hashId)) {
        setSelectedId(hashId);
      }
    };
    syncFromHash();
    window.addEventListener("hashchange", syncFromHash);
    return () => window.removeEventListener("hashchange", syncFromHash);
  }, []);

  const selectProgram = useCallback((id: string) => {
    setSelectedId(id);
    window.history.replaceState(null, "", `#${id}`);
  }, []);

  const selected = useMemo(
    () => findProgramById(selectedId) ?? (defaultProgramId ? findProgramById(defaultProgramId) : null),
    [selectedId],
  );
  const selectedHash = selected ? `#${selected.program.id}` : "";

  const onAction = useCallback((event: ActionEvent) => {
    const custom = runLibraryAction(event);
    if (custom) {
      void custom.then((ok) => setNotice(ok ? "Copied to the clipboard" : "Could not copy"));
      return;
    }
    if (event.type === "open_url") {
      const url = webUrl((event.params as { url?: unknown })?.url);
      if (url) window.open(url, "_blank", "noopener,noreferrer");
      return;
    }
    const context = (event.params as { context?: unknown })?.context;
    setNotice(`Sent to the assistant: “${event.humanFriendlyMessage}”${context ? ` with ${JSON.stringify(context)}` : ""}`);
  }, []);

  return (
    <div className={`gallery${theme === "dark" ? " dark" : ""}`} data-theme={theme} data-openui-theme={theme}>
      <header className="gallery-top">
        <div>
          <a href="/open-ui/catalog" className="gallery-name">OpenUI</a>
          <span className="gallery-divider" />
          <span className="gallery-sub">Component gallery</span>
        </div>
        <nav className="gallery-theme" aria-label="Theme">
          <a href={`?theme=light${selectedHash}`} aria-current={theme === "light" ? "page" : undefined}>Light</a>
          <a href={`?theme=dark${selectedHash}`} aria-current={theme === "dark" ? "page" : undefined}>Dark</a>
        </nav>
      </header>
      <main className="gallery-content">
        <div className="gallery-intro">
          <h1>Primitives, composed by the model</h1>
          <p>Hand-written OpenUI Lang 1.0 programs rendered by the 1.0 Renderer with this app&apos;s library. {Object.keys(library.components).length} components and {Object.keys(library.functions).length} functions.</p>
          <nav className="gallery-groups" aria-label="Example groups">
            {sections.map((section) => (
              <button
                key={section.title}
                type="button"
                aria-pressed={selected?.section === section}
                onClick={() => selectProgram(section.programs[0].id)}
              >
                {section.title}
                <span aria-hidden="true">{section.programs.length}</span>
              </button>
            ))}
          </nav>
          {selected && (
            <nav key={selected.section.title} className="gallery-index" aria-label={selected.section.title}>
              {selected.section.programs.map((p) => (
                <button
                  key={p.id}
                  ref={selected.program.id === p.id ? revealSelectedExample : undefined}
                  type="button"
                  aria-pressed={selected.program.id === p.id}
                  onClick={() => selectProgram(p.id)}
                >
                  {p.title}
                </button>
              ))}
            </nav>
          )}
        </div>
        {selected && (
          <Example key={selected.program.id} program={selected.program} onAction={onAction} />
        )}
      </main>
      {notice && (
        <div className="gallery-notice" role="status">
          <span>{notice}</span>
          <button type="button" aria-label="Dismiss" onClick={() => setNotice("")}>×</button>
        </div>
      )}
    </div>
  );
}

"use client";

import { Button as ShadcnButton } from "@/shared/ui/button";
import { CodeBlock, CodeBlockActions, CodeBlockContent, CodeBlockCopyButton, CodeBlockHeader, CodeBlockTitle } from "@/shared/ui/code-block";
import { Popover as ShadcnPopover, PopoverContent, PopoverTrigger } from "@/shared/ui/popover";
import { defineComponent, useIsStreaming } from "@openuidev/react-lang";
import katex from "katex";
import "katex/dist/katex.min.css";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { z } from "zod/v4";
import { inline } from "./markdown";
import { children, cx } from "./style";

const str = (value: unknown) => (value == null ? "" : String(value));
/** A slot that takes a component, a list of them, or plain text. */
const slot = z.union([z.string(), children]);
type Render = (value: unknown) => ReactNode;
const renderSlot = (value: unknown, renderNode: Render) =>
  typeof value === "string" || typeof value === "number" ? inline(String(value)) : renderNode(Array.isArray(value) ? value.flat() : value);

// Carousel
export const Carousel = defineComponent({
  name: "Carousel",
  props: z.object({ children, itemWidth: z.number().optional(), gap: z.number().optional() }),
  description: "Horizontal row that scrolls and snaps, each child an item itemWidth px wide (default 240): photos, cards, options, days.",
  component: function CarouselView({ props, renderNode }) {
    const ref = useRef<HTMLDivElement>(null);
    const [edges, setEdges] = useState({ start: true, end: true });
    const items = (Array.isArray(props.children) ? props.children.flat() : []).filter((c) => c != null);
    const width = Math.min(640, Math.max(80, props.itemWidth ?? 240));
    useLayoutEffect(() => {
      const el = ref.current;
      if (!el) return;
      const read = () => setEdges({ start: el.scrollLeft < 4, end: el.scrollLeft + el.clientWidth > el.scrollWidth - 4 });
      read();
      el.addEventListener("scroll", read, { passive: true });
      const observer = new ResizeObserver(read);
      observer.observe(el);
      return () => {
        el.removeEventListener("scroll", read);
        observer.disconnect();
      };
    }, [items.length]);
    const page = (dir: number) => ref.current?.scrollBy({ left: dir * ref.current.clientWidth * 0.85, behavior: "smooth" });
    return (
      <div data-openui-component="Carousel" className="iui-carousel">
        <div ref={ref} className="iui-carousel-track" style={{ gap: props.gap != null ? Math.max(0, props.gap) * 4 : undefined }}>
          {items.map((item, i) => (
            <div key={i} className="iui-carousel-item" style={{ width }}>
              {renderNode(item)}
            </div>
          ))}
        </div>
        {!edges.start && (
          <button type="button" className="iui-carousel-nav is-prev" aria-label="Previous" onClick={() => page(-1)}>
            <ChevronLeft size={18} />
          </button>
        )}
        {!edges.end && (
          <button type="button" className="iui-carousel-nav is-next" aria-label="Next" onClick={() => page(1)}>
            <ChevronRight size={18} />
          </button>
        )}
      </div>
    );
  },
});

// Popover
export const Popover = defineComponent({
  name: "Popover",
  props: z.object({ trigger: slot, content: slot }),
  description: 'Shows content in a small panel when the trigger is clicked: a definition, a source, details behind an Icon("info", "sm").',
  component: function PopoverView({ props, renderNode }) {
    const trigger = useRef<HTMLElement>(null);
    const componentTrigger = typeof props.trigger !== "string";
    const triggerNode = props.trigger as { typeName?: string };
    const interactiveTrigger = componentTrigger && ["Button", "IconButton", "Link", "Pressable"].includes(triggerNode?.typeName ?? "");
    const [theme, setTheme] = useState<string>();
    const readTheme = () => {
      const container = trigger.current?.closest("[data-openui-theme], [data-theme]");
      setTheme(container?.getAttribute("data-openui-theme") ?? container?.getAttribute("data-theme") ?? undefined);
    };
    return (
      <ShadcnPopover onOpenChange={(nextOpen) => { if (nextOpen) readTheme(); }}>
        <PopoverTrigger
          data-openui-component="Popover"
          ref={(element) => { trigger.current = element; }}
          nativeButton={!componentTrigger}
          role={interactiveTrigger ? "presentation" : undefined}
          tabIndex={interactiveTrigger ? -1 : undefined}
          render={componentTrigger ? <span className="inline-flex" /> : <ShadcnButton variant="outline" />}
        >
          {renderSlot(props.trigger, renderNode)}
        </PopoverTrigger>
        <PopoverContent data-openui-component="Popover" finalFocus={() => trigger.current?.querySelector<HTMLElement>("button, a[href], [tabindex='0']") ?? trigger.current} align="start" sideOffset={8} data-theme={theme} className={cx("max-w-[calc(100vw-24px)]", theme === "dark" && "dark")}>
          {renderSlot(props.content, renderNode)}
        </PopoverContent>
      </ShadcnPopover>
    );
  },
});

// Code, quote, math
export const Code = defineComponent({
  name: "Code",
  props: z.object({ code: z.string(), language: z.string().optional() }),
  description: "Code block with a copy button.",
  component: ({ props }) => {
    const code = str(props.code);
    return (
      <CodeBlock data-openui-component="Code">
        <CodeBlockHeader>
          <CodeBlockTitle>{str(props.language) || "code"}</CodeBlockTitle>
          <CodeBlockActions>
            <CodeBlockCopyButton value={code} aria-label="Copy code" />
          </CodeBlockActions>
        </CodeBlockHeader>
        <CodeBlockContent>{code}</CodeBlockContent>
      </CodeBlock>
    );
  },
});

export const Quote = defineComponent({
  name: "Quote",
  props: z.object({ text: z.string(), cite: z.string().optional() }),
  description: "A quotation or a callout with a side rule; cite names the source.",
  component: ({ props }) => (
    <blockquote data-openui-component="Quote" className="iui-quote">
      <p>{inline(str(props.text))}</p>
      {props.cite ? <cite>{inline(str(props.cite))}</cite> : null}
    </blockquote>
  ),
});

export const MathBlock = defineComponent({
  name: "Math",
  props: z.object({ tex: z.string(), inline: z.boolean().optional() }),
  description: 'LaTeX formula, e.g. Math("E = mc^2"); inline true to sit in a Text list.',
  component: ({ props }) => {
    const html = katex.renderToString(str(props.tex), { displayMode: !props.inline, throwOnError: false, trust: false, strict: "ignore", output: "htmlAndMathml" });
    // KaTeX escapes its input and is configured without \href or \includegraphics.
    return props.inline ? <span data-openui-component="Math" className="iui-math" dangerouslySetInnerHTML={{ __html: html }} /> : <div data-openui-component="Math" className="iui-math is-block" dangerouslySetInnerHTML={{ __html: html }} />;
  },
});

// Media
const YT = /(?:youtu\.be\/|[?&]v=|\/embed\/|\/shorts\/)([\w-]{11})|^([\w-]{11})$/;

export const YouTube = defineComponent({
  name: "YouTube",
  props: z.object({ video: z.string(), title: z.string().optional() }),
  description: "Embedded YouTube video by id or URL. Only a video you know exists.",
  component: ({ props }) => {
    const m = YT.exec(str(props.video).trim());
    const id = m?.[1] ?? m?.[2];
    if (!id) return null;
    return (
      <div data-openui-component="YouTube" className="iui-video">
        <iframe
          src={`https://www.youtube-nocookie.com/embed/${id}`}
          title={str(props.title) || "YouTube video"}
          loading="lazy"
          allow="accelerometer; encrypted-media; gyroscope; picture-in-picture; fullscreen"
          referrerPolicy="strict-origin-when-cross-origin"
          sandbox="allow-scripts allow-same-origin allow-presentation allow-popups"
        />
      </div>
    );
  },
});

// Play
export const Flashcard = defineComponent({
  name: "Flashcard",
  props: z.object({ front: slot, back: slot, hint: z.string().optional() }),
  description: "Card that flips between front and back when tapped. Put several in a Carousel or Grid.",
  component: function FlashcardView({ props, renderNode }) {
    const [flipped, setFlipped] = useState(false);
    const face = (value: unknown) => (typeof value === "string" ? <span className="iui-flashcard-word">{inline(value)}</span> : renderSlot(value, renderNode));
    return (
      <button data-openui-component="Flashcard" type="button" className={cx("iui-flashcard", flipped && "is-flipped")} aria-pressed={flipped} onClick={() => setFlipped(!flipped)}>
        <span className="iui-flashcard-inner">
          <span className="iui-flashcard-face is-front" aria-hidden={flipped}>
            {face(props.front)}
            <span className="iui-flashcard-hint">{str(props.hint) || "Tap to flip"}</span>
          </span>
          <span className="iui-flashcard-face is-back" aria-hidden={!flipped}>
            {face(props.back)}
          </span>
        </span>
      </button>
    );
  },
});

const CONFETTI = ["var(--iui-chart-1)", "var(--iui-chart-2)", "var(--iui-chart-3)", "var(--iui-chart-4)", "var(--iui-chart-5)", "var(--iui-chart-6)"];

export const Celebration = defineComponent({
  name: "Celebration",
  props: z.object({ when: z.boolean() }),
  description: "Bursts confetti when its condition turns true, e.g. Celebration($score == 5) at the end of a quiz.",
  component: function CelebrationView({ props }) {
    const streaming = useIsStreaming();
    const [burst, setBurst] = useState(0);
    const was = useRef<boolean | null>(null);
    useEffect(() => {
      if (streaming) return;
      const now = props.when === true;
      if (was.current === false && now) setBurst((n) => n + 1);
      was.current = now;
    }, [props.when, streaming]);
    useEffect(() => {
      if (!burst) return;
      const t = setTimeout(() => setBurst(0), 2200);
      return () => clearTimeout(t);
    }, [burst]);
    if (!burst || typeof document === "undefined") return null;
    return createPortal(
      <div data-openui-component="Celebration" className="iui-confetti" aria-hidden key={burst}>
        {Array.from({ length: 70 }, (_, i) => (
          <i
            key={i}
            style={{
              left: `${(i * 37) % 100}%`,
              background: CONFETTI[i % CONFETTI.length],
              animationDelay: `${(i % 10) * 40}ms`,
              animationDuration: `${1200 + ((i * 53) % 900)}ms`,
              ["--x" as string]: `${((i * 71) % 200) - 100}px`,
              ["--r" as string]: `${(i * 97) % 720}deg`,
            }}
          />
        ))}
      </div>,
      document.body,
    );
  },
});

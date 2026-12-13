"use client";

import { Badge as ShadcnBadge } from "@/shared/ui/badge";
import { Label as ShadcnLabel } from "@/shared/ui/label";
import { defineComponent } from "@openuidev/react-lang";
import { ArrowUpRight } from "lucide-react";
import { Fragment } from "react";
import { z } from "zod/v4";
import { Glyph } from "./glyph";
import { inline, MarkdownBlocks } from "./markdown";
import { documentLinkUrl } from "@/shared/lib/web-url";
import { children, color, cx, fg } from "./style";

const str = (value: unknown) => (value == null ? "" : String(value));
const HEADING_LEVEL: Record<string, number> = { "3xl": 1, "2xl": 2, xl: 2, lg: 2, md: 3, sm: 4 };

export const Title = defineComponent({
  name: "Title",
  props: z.object({
    text: z.string(),
    size: z.enum(["sm", "md", "lg", "xl", "2xl", "3xl"]).optional(),
    color: color.optional(),
  }),
  description: "Heading; md for a card title, lg for a section, 2xl for a big number.",
  component: ({ props }) => {
    const sizeName = props.size ?? "md";
    return (
      <div data-openui-component="Title" role="heading" aria-level={HEADING_LEVEL[sizeName] ?? 3} className={`iui-title iui-title-${sizeName}`} style={{ color: fg(props.color) }}>
        {inline(str(props.text))}
      </div>
    );
  },
});

/** Text, or a run of strings and inline components such as Icon, Badge, Link or Math. */
const richText = z.union([z.string(), children]);
const isNode = (value: unknown) => !!value && typeof value === "object" && (value as { type?: unknown }).type === "element";

export const Text = defineComponent({
  name: "Text",
  props: z.object({
    text: richText,
    size: z.enum(["xs", "sm", "md", "lg"]).optional(),
    color: color.optional(),
    weight: z.enum(["normal", "medium", "semibold"]).optional(),
    italic: z.boolean().optional(),
    lineThrough: z.boolean().optional(),
    tabularNums: z.boolean().optional(),
    maxLines: z.number().optional(),
  }),
  description: "Paragraph; supports **bold**, *italic*, `code` and [links](https://…). text may be a list mixing strings and inline components: [Icon(\"clock\", \"sm\"), \" 25 min · \", Badge(\"Easy\")].",
  component: ({ props, renderNode }) => {
    // Keep block-formatted prose readable even when the model chooses Text.
    if (typeof props.text === "string" && /^(?:#{1,6}\s|\s*[-*+]\s|\s*\d+[.)]\s|>\s|```|\|.*\|)/m.test(props.text)) {
      return <div data-openui-component="Text" className={cx("iui-text", "iui-markdown", props.size && `iui-text-${props.size}`)} style={{ color: fg(props.color) }}><MarkdownBlocks text={props.text} /></div>;
    }
    const lines = props.maxLines && props.maxLines > 0 ? Math.round(props.maxLines) : undefined;
    return (
      <p
        data-openui-component="Text"
        className={cx("iui-text", props.size && `iui-text-${props.size}`, props.weight && `iui-weight-${props.weight}`, lines ? "iui-clamp" : undefined)}
        style={{
          color: fg(props.color),
          fontStyle: props.italic ? "italic" : undefined,
          textDecoration: props.lineThrough ? "line-through" : undefined,
          fontVariantNumeric: props.tabularNums ? "tabular-nums" : undefined,
          WebkitLineClamp: lines,
        }}
      >
        {Array.isArray(props.text)
          ? (props.text as unknown[]).flat().map((part, i) =>
              isNode(part) ? <span key={i} className="iui-inline">{renderNode(part)}</span> : <Fragment key={i}>{inline(str(part), `t${i}`)}</Fragment>,
            )
          : inline(str(props.text))}
      </p>
    );
  },
});

export const Caption = defineComponent({
  name: "Caption",
  props: z.object({ text: z.string(), color: color.optional() }),
  description: "Small secondary text.",
  component: ({ props }) => (
    <p data-openui-component="Caption" className="iui-caption" style={{ color: fg(props.color) }}>
      {inline(str(props.text))}
    </p>
  ),
});

export const Label = defineComponent({
  name: "Label",
  props: z.object({ text: z.string() }),
  description: "Field or group label.",
  component: ({ props }) => <ShadcnLabel data-openui-component="Label" className="inline-flex">{str(props.text)}</ShadcnLabel>,
});

export const Badge = defineComponent({
  name: "Badge",
  props: z.object({
    text: z.string(),
    color: z.enum(["neutral", "info", "success", "warning", "danger", "purple", "pink"]).optional(),
    icon: z.string().optional(),
    variant: z.enum(["default", "secondary", "destructive", "outline", "ghost", "link"]).optional(),
  }),
  description: "Pill tag; icon is an optional leading lucide name. variant uses canonical shadcn variants; color is an optional semantic extension.",
  component: ({ props }) => {
    const tone = props.variant === "destructive" ? "danger" : props.variant ? undefined : props.color;
    const semanticStyle = tone && tone !== "neutral" ? {
      background: `var(--iui-${tone}-soft)`,
      color: `var(--iui-${tone})`,
    } : undefined;
    return (
      <ShadcnBadge
        data-openui-component="Badge"
        variant={props.variant ?? (props.color === "danger" ? "destructive" : props.color ? "secondary" : "default")}
        className="max-w-full self-start align-middle"
        style={semanticStyle}
      >
        {props.icon ? <span data-icon="inline-start" className="inline-flex [&>svg]:size-2.5"><Glyph name={props.icon} size={10} /></span> : null}
        {str(props.text)}
      </ShadcnBadge>
    );
  },
});

export const Link = defineComponent({
  name: "Link",
  props: z.object({ text: z.string(), url: z.string() }),
  description: "Opens an http(s) URL in a new tab.",
  component: ({ props }) => {
    const href = documentLinkUrl(props.url);
    if (!href) return <span data-openui-component="Link">{str(props.text)}</span>;
    return (
      <a data-openui-component="Link" className="iui-link" href={href} target="_blank" rel="noopener noreferrer">
        {str(props.text) || (href.startsWith("/") ? "공시 근거" : new URL(href).hostname)}
        <ArrowUpRight aria-hidden className="iui-link-arrow" />
      </a>
    );
  },
});

type ItemElement = { type: "element"; typeName: string; props: Record<string, unknown> };
const isItem = (value: unknown): value is ItemElement =>
  !!value && typeof value === "object" && (value as ItemElement).type === "element" && (value as ItemElement).typeName === "ListItem";

export const ListItem = defineComponent({
  name: "ListItem",
  props: z.object({
    title: z.string(),
    description: z.string().optional(),
    marker: z.string().optional(),
    children: children.optional(),
  }),
  description: "marker replaces the bullet or number, e.g. a time or an emoji.",
  // Rendered by List; on its own it shows its content.
  component: ({ props, renderNode }) => (
    <div data-openui-component="ListItem" className="iui-list-body">
      <div className="iui-list-title">{inline(str(props.title))}</div>
      {props.description ? <div className="iui-list-description">{inline(str(props.description))}</div> : null}
      {props.children ? <div className="iui-list-children">{renderNode(props.children)}</div> : null}
    </div>
  ),
});

export const List = defineComponent({
  name: "List",
  props: z.object({
    items: z.array(z.union([z.string(), ListItem.ref])),
    marker: z.enum(["bullet", "number", "none"]).optional(),
    timeline: z.boolean().optional(),
  }),
  description: "timeline joins the markers with a line.",
  component: ({ props, renderNode }) => {
    const items = (Array.isArray(props.items) ? props.items.flat() : []) as unknown[];
    const marker = props.marker ?? "bullet";
    const textMarkers = items.some((item) => isItem(item) && typeof item.props.marker === "string" && item.props.marker.length > 2);
    const Tag = marker === "number" ? "ol" : "ul";
    return (
      <Tag data-openui-component="List" className={cx("iui-list", `iui-list-${marker}`, props.timeline && "iui-timeline", textMarkers && "iui-list-wide")}>
        {items.map((item, i) => {
          if (item == null) return null;
          const custom = isItem(item) && typeof item.props.marker === "string" && item.props.marker ? item.props.marker : null;
          const step = !!custom && /^[0-9A-Za-z]{1,2}$/.test(custom);
          const rich = isItem(item) && (!!item.props.description || !!item.props.children);
          return (
            <li key={i} className={cx(rich && "iui-list-rich")}>
              <span className={cx("iui-list-marker", custom && (step ? "iui-list-marker-chip" : "iui-list-marker-text"))} aria-hidden={!custom}>
                {step ? <span>{custom}</span> : custom ?? (marker === "number" ? i + 1 : null)}
              </span>
              {isItem(item) ? renderNode(item) : <div className="iui-list-body">{inline(str(item))}</div>}
            </li>
          );
        })}
      </Tag>
    );
  },
});

export const Markdown = defineComponent({
  name: "Markdown",
  props: z.object({ text: z.string() }),
  description: "Prose with headings, lists, quotes, code and tables.",
  component: ({ props }) => (
    <div data-openui-component="Markdown" className="iui-markdown">
      <MarkdownBlocks text={str(props.text)} />
    </div>
  ),
});

import { CHART_COLOR_NAMES, chartColor, parseChartColorToken } from "@/shared/lib/openui-palette";
import { tagSchemaId } from "@openuidev/react-lang";
import type { CSSProperties } from "react";
import { z } from "zod/v4";

// Safety
// A model-written style value could otherwise load a resource: `background: url(...)`.
const UNSAFE_CSS = /(url|image|image-set|cross-fade|element|expression|paint|var|attr|env)\s*\(|@import|[\\;{}<>]/i;
const isSafeCss = (value: string) => !UNSAFE_CSS.test(value);

export { webUrl } from "@/shared/lib/web-url";

// Shared prop schemas
/** Children slot: any component, or a list of them (from @Each). Printed as `Node[]`. */
const node = z.any();
tagSchemaId(node, "Node");
export const children = z.array(node);

const STATUS = ["info", "success", "warning", "danger", "purple", "pink"] as const;
export const color = z.enum([
  "ink", "muted", "faint", "canvas", "surface", "surface-strong", "border",
  ...STATUS, ...CHART_COLOR_NAMES, "chart-up", "chart-down", "chart-neutral",
]);
tagSchemaId(color, "Color");

/** A px number or a CSS length such as "50%". Printed as `Length`. */
export const length = z.union([z.number(), z.string()]);
tagSchemaId(length, "Length");

export const radiusSchema = z.union([z.enum(["sm", "md", "lg", "xl", "full"]), z.number()]);
tagSchemaId(radiusSchema, "Radius");

export const option = z.union([z.string(), z.object({ value: z.string(), label: z.string() })]);
export type Option = z.infer<typeof option>;
export const toOption = (o: Option) => (typeof o === "string" ? { value: o, label: o } : o);

// Values to CSS
const FOREGROUND: Record<string, string> = {
  ink: "var(--iui-ink)",
  muted: "var(--iui-muted)",
  faint: "var(--iui-faint)",
  canvas: "var(--iui-canvas)",
  surface: "var(--iui-surface)",
  ...Object.fromEntries(STATUS.map((s) => [s, `var(--iui-${s})`])),
};
const TEXT_COLORS: Record<string, string> = {
  ...FOREGROUND,
  "surface-strong": "var(--iui-surface-strong)",
  border: "var(--iui-border)",
};
const BACKGROUND: Record<string, string> = {
  ...TEXT_COLORS,
  ...Object.fromEntries(STATUS.map((s) => [s, `var(--iui-${s}-soft)`])),
};

const cssValue = (value: unknown) => (typeof value === "string" && value.trim() && isSafeCss(value) ? value.trim() : undefined);

function chartValue(value: string) {
  const token = parseChartColorToken(value);
  return token ? chartColor(token) : undefined;
}

/** SVG paint also supports safe CSS colors. */
export const svgPaint = (value: unknown) => (typeof value === "string" ? (FOREGROUND[value] ?? chartValue(value) ?? cssValue(value)) : undefined);

// Dynamic expressions and saved programs can reach the renderer without schema validation.
const tokens = new Set(color.options);
function tokenValue(value: unknown, palette: Record<string, string>) {
  return typeof value === "string" && tokens.has(value) ? palette[value] ?? chartValue(value) : undefined;
}

export const fg = (value: unknown) => tokenValue(value, TEXT_COLORS);
export const bg = (value: unknown) => tokenValue(value, BACKGROUND);

export function onColor(background: unknown): CSSProperties {
  if (typeof background !== "string" || !tokens.has(background) || !parseChartColorToken(background)) return {};
  const ink = "var(--chart-surface)";
  return {
    color: ink,
    "--iui-ink": ink,
    "--iui-muted": `color-mix(in srgb, ${ink} 72%, transparent)`,
    "--iui-faint": `color-mix(in srgb, ${ink} 55%, transparent)`,
  } as CSSProperties;
}

/** Spacing in 4px steps. */
export const space = (value: unknown) => (typeof value === "number" && Number.isFinite(value) ? `${Math.max(0, value) * 4}px` : undefined);

export function size(value: unknown): string | undefined {
  if (typeof value === "number" && Number.isFinite(value)) return `${Math.max(0, value)}px`;
  if (typeof value !== "string") return undefined;
  if (/^\d+(\.\d+)?$/.test(value.trim())) return `${value.trim()}px`;
  return /^\d+(\.\d+)?(px|%|em|rem|vh|vw|fr)$|^auto$/.test(value.trim()) ? value.trim() : undefined;
}

const RADIUS: Record<string, string> = {
  sm: "var(--iui-radius-sm)",
  md: "var(--iui-radius-md)",
  lg: "var(--iui-radius-lg)",
  xl: "var(--iui-radius-xl)",
  full: "999px",
};
export const radius = (value: unknown) => (typeof value === "string" ? RADIUS[value] : size(value));

export const cx = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(" ") || undefined;

/** A short plain-text name for an element, from its rendered text, for action messages. */
export const textOf = (element: HTMLElement | null) => (element?.innerText ?? "").replace(/\s+/g, " ").trim().slice(0, 120);

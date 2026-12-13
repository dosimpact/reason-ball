import { CHART_COLOR_TOKENS, parseChartColorToken, type ChartColorToken } from "@/shared/lib/openui-palette";

export { chartColor, chartDirectionToken, chartSeriesToken } from "@/shared/lib/openui-palette";

const CANVAS_TOKENS = [...CHART_COLOR_TOKENS, "chart-surface", "chart-axis", "chart-grid"] as const;

type CanvasToken = typeof CANVAS_TOKENS[number];
export type CanvasChartColors = Record<CanvasToken, string>;
export type ResolveChartColor = (input: string | undefined, fallback: ChartColorToken) => string;

function readPixel(context: CanvasRenderingContext2D, color: string) {
  context.clearRect(0, 0, 1, 1);
  context.fillStyle = "transparent";
  context.fillStyle = color;
  context.fillRect(0, 0, 1, 1);
  return context.getImageData(0, 0, 1, 1).data;
}

// Map saved CSS colors to the nearest palette hue so their meaning survives theme changes.
const HUE_TOKENS: [number, ChartColorToken][] = [
  [6, "chart-8"], [29, "chart-4"], [70, "chart-7"], [170, "chart-2"],
  [193, "chart-6"], [217, "chart-1"], [258, "chart-3"], [328, "chart-5"],
];

function legacyColorToken(context: CanvasRenderingContext2D, color: string, fallback: ChartColorToken): ChartColorToken {
  if (!CSS.supports("color", color) || /var\(|currentcolor|\b(?:inherit|initial|unset|revert(?:-layer)?)\b/i.test(color)) return fallback;
  const [red, green, blue, alpha] = readPixel(context, color);
  if (alpha < 128) return fallback;
  const maximum = Math.max(red, green, blue);
  const spread = maximum - Math.min(red, green, blue);
  if (spread < 32) return "chart-neutral";
  const sector = maximum === red ? (green - blue) / spread : maximum === green ? 2 + (blue - red) / spread : 4 + (red - green) / spread;
  const hue = (sector * 60 + 360) % 360;
  const distance = (anchor: number) => Math.min(Math.abs(anchor - hue), 360 - Math.abs(anchor - hue));
  const token = HUE_TOKENS.reduce((closest, candidate) => distance(candidate[0]) < distance(closest[0]) ? candidate : closest)[1];
  if ((token === "chart-2" && fallback === "chart-up") || (token === "chart-8" && fallback === "chart-down")) return fallback;
  return token;
}

function chartColorContext(document: Document) {
  const pixel = document.createElement("canvas");
  pixel.width = pixel.height = 1;
  return pixel.getContext("2d", { willReadFrequently: true });
}

export function createChartTokenResolver(document: Document) {
  let context: CanvasRenderingContext2D | null | undefined;
  return (value: string | undefined, fallback: ChartColorToken): ChartColorToken => {
    const color = value?.trim();
    if (!color) return fallback;
    const token = parseChartColorToken(color);
    if (token) return token;
    if (context === undefined) context = chartColorContext(document);
    return context ? legacyColorToken(context, color, fallback) : fallback;
  };
}

/** Lightweight Charts requires sRGB strings. Convert the inherited design tokens in the browser. */
export function observeCanvasChartColors(
  element: HTMLElement,
  apply: (colors: CanvasChartColors, resolve: ResolveChartColor) => void,
) {
  const context = chartColorContext(element.ownerDocument);
  if (!context) throw new Error("Chart colors require a 2D rendering context.");
  const resolveToken = createChartTokenResolver(element.ownerDocument);
  let previous: CanvasChartColors | undefined;
  const update = () => {
    const style = getComputedStyle(element);
    const colors = Object.fromEntries(CANVAS_TOKENS.map(token => {
      const variable = parseChartColorToken(token) ? `--iui-${token}` : `--${token}`;
      const [red, green, blue] = readPixel(context, style.getPropertyValue(variable).trim());
      return [token, `rgb(${red}, ${green}, ${blue})`];
    })) as CanvasChartColors;
    if (previous && CANVAS_TOKENS.every(token => previous?.[token] === colors[token])) return;
    previous = colors;
    apply(colors, (input, fallback) => colors[resolveToken(input, fallback)]);
  };
  update();
  const observer = new MutationObserver(update);
  for (let ancestor: HTMLElement | null = element; ancestor; ancestor = ancestor.parentElement) {
    observer.observe(ancestor, { attributes: true, attributeFilter: ["class", "data-theme", "data-openui-theme"] });
  }
  return () => observer.disconnect();
}

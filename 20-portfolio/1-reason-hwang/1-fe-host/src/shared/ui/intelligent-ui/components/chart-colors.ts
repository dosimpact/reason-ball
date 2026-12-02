const SERIES_TOKENS = [
  "chart-1", "chart-2", "chart-3", "chart-4", "chart-5", "chart-6", "chart-7", "chart-8",
] as const;
const DATA_TOKENS = [...SERIES_TOKENS, "chart-up", "chart-down", "chart-neutral"] as const;
const CANVAS_TOKENS = [...DATA_TOKENS, "chart-surface", "chart-axis", "chart-grid"] as const;

type DataToken = typeof DATA_TOKENS[number];
type CanvasToken = typeof CANVAS_TOKENS[number];
export type CanvasChartColors = Record<CanvasToken, string>;
export type ResolveChartColor = (input: string | undefined, fallback: DataToken) => string;

export const chartSeriesToken = (index: number) => SERIES_TOKENS[index % SERIES_TOKENS.length];
export const chartColor = (token: DataToken) => `var(--${token})`;
export const chartDirectionToken = (change: number) => change > 0 ? "chart-up" : change < 0 ? "chart-down" : "chart-neutral";

function readPixel(context: CanvasRenderingContext2D, color: string) {
  context.clearRect(0, 0, 1, 1);
  context.fillStyle = "transparent";
  context.fillStyle = color;
  context.fillRect(0, 0, 1, 1);
  return context.getImageData(0, 0, 1, 1).data;
}

// Map saved CSS colors to the nearest palette hue so their meaning survives theme changes.
const HUE_TOKENS: [number, DataToken][] = [
  [0, "chart-8"], [28, "chart-4"], [67, "chart-7"], [156, "chart-2"],
  [189, "chart-6"], [222, "chart-1"], [264, "chart-3"], [322, "chart-5"],
];

function legacyColorToken(context: CanvasRenderingContext2D, color: string, fallback: DataToken): DataToken {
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

function configuredToken(context: CanvasRenderingContext2D, value: string | undefined, fallback: DataToken) {
  if (!value) return fallback;
  const color = value.trim().toLowerCase();
  const token = color.replace(/^var\(--(?:iui-)?(chart-[\w-]+)\)$/, "$1").replace(/^chart([1-8])$/, "chart-$1");
  return DATA_TOKENS.find(allowed => allowed === token) ?? legacyColorToken(context, color, fallback);
}

/** Lightweight Charts requires sRGB strings. Convert the inherited design tokens in the browser. */
export function observeCanvasChartColors(
  element: HTMLElement,
  apply: (colors: CanvasChartColors, resolve: ResolveChartColor) => void,
) {
  const pixel = element.ownerDocument.createElement("canvas");
  pixel.width = pixel.height = 1;
  const context = pixel.getContext("2d", { willReadFrequently: true });
  if (!context) throw new Error("Chart colors require a 2D rendering context.");
  let previous: CanvasChartColors | undefined;
  const update = () => {
    const style = getComputedStyle(element);
    const colors = Object.fromEntries(CANVAS_TOKENS.map(token => {
      const [red, green, blue] = readPixel(context, style.getPropertyValue(`--${token}`).trim());
      return [token, `rgb(${red}, ${green}, ${blue})`];
    })) as CanvasChartColors;
    if (previous && CANVAS_TOKENS.every(token => previous?.[token] === colors[token])) return;
    previous = colors;
    apply(colors, (input, fallback) => colors[configuredToken(context, input, fallback)]);
  };
  update();
  const observer = new MutationObserver(update);
  for (let ancestor: HTMLElement | null = element; ancestor; ancestor = ancestor.parentElement) {
    observer.observe(ancestor, { attributes: true, attributeFilter: ["class", "data-theme", "data-openui-theme"] });
  }
  return () => observer.disconnect();
}

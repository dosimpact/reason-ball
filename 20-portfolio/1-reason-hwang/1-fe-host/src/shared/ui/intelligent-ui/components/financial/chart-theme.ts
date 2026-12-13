import { ColorType } from "lightweight-charts";
import type { CanvasChartColors } from "../chart-colors";

// Canvas labels do not inherit CSS, so both chart types use the container's resolved font.
export function financialChartLayout(element: HTMLElement) {
  return { attributionLogo: true, fontFamily: getComputedStyle(element).fontFamily };
}

export function financialChartTheme(colors: CanvasChartColors) {
  const borderColor = colors["chart-grid"];
  const guide = { color: colors["chart-neutral"], labelBackgroundColor: colors["chart-neutral"] };
  return {
    layout: {
      background: { type: ColorType.Solid as const, color: colors["chart-surface"] },
      textColor: colors["chart-axis"],
      panes: { separatorColor: borderColor, separatorHoverColor: colors["chart-neutral"] },
    },
    grid: { horzLines: { color: borderColor }, vertLines: { color: borderColor } },
    crosshair: { horzLine: guide, vertLine: guide },
    leftPriceScale: { borderColor },
    rightPriceScale: { borderColor },
    timeScale: { borderColor },
  };
}

export function candlestickColors(colors: CanvasChartColors) {
  return {
    upColor: colors["chart-up"],
    downColor: colors["chart-down"],
    wickUpColor: colors["chart-up"],
    wickDownColor: colors["chart-down"],
  };
}

export function translucentChartColor(color: string, opacity: number) {
  return color.replace("rgb(", "rgba(").replace(")", `, ${opacity})`);
}

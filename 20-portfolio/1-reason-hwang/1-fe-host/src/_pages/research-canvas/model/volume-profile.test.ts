import { describe, expect, it } from "vitest";
import { volumeProfile } from "./volume-profile";
import type { FinancialSnapshot } from "@/shared/ui/intelligent-ui";

function prices(data: [number, number][]): FinancialSnapshot {
  return { schemaVersion: 2, catalogVersion: "test", currency: "USD", indicators: [], bars: data.map(([price, volume], index) => ({
    time: "2026-11-" + String(index + 1).padStart(2, "0"), open: price, low: price, high: price, close: price, volume,
  })) };
}

describe("volume-weighted support and resistance", () => {
  it("ranks volume independently on each side of the latest close", () => {
    const { levels, chart } = volumeProfile(prices([[10, 20], [10, 50], [20, 80], [30, 50], [40, 120], [50, 150], [60, 3], [35, 0]]));
    expect(levels.map(row => [row.kind, row.price, row.volume])).toEqual([
      ["지지", 20, 80], ["지지", 10, 70], ["저항", 50, 150], ["저항", 40, 120],
    ]);
    expect(chart.indicators.every(line => line.series[0].values.length === 8)).toBe(true);
  });

  it("keeps genuinely absent levels empty for flat or zero-volume series", () => {
    expect(volumeProfile(prices([[10, 20], [10, 30]])).levels).toEqual([]);
    expect(volumeProfile(prices([[8, 0], [11, 0]])).levels).toEqual([]);
  });
});

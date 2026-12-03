"use client";

import { defineComponent } from "@openuidev/react-lang";
import type { ReactNode } from "react";
import { z } from "zod/v4";
import { chartColor, chartDirectionToken, chartSeriesToken } from "../chart-colors";
import { children } from "../style";

const datum = z.object({ label: z.string(), value: z.number() });
const format = (value: number, unit = "") => [value.toLocaleString("ko-KR", { maximumFractionDigits: 4 }), unit].filter(Boolean).join(" ");
const seriesColor = (index: number) => chartColor(chartSeriesToken(index));

function Figure({ title, plot, children }: { title: string; plot?: ReactNode; children?: ReactNode }) {
  return <figure className="iui-research-canvas-figure" aria-label={title}>
    <figcaption>{title}</figcaption>
    {plot ?? <p>표시할 데이터가 없습니다.</p>}
    {children}
  </figure>;
}

function Values({ columns, rows }: { columns: string[]; rows: string[][] }) {
  return <details className="iui-research-canvas-disclosure">
    <summary>차트 데이터</summary>
    <div className="iui-research-canvas-table-wrap"><table>
      <thead><tr>{columns.map((column, index) => <th scope="col" key={index}>{column}</th>)}</tr></thead>
      <tbody>{rows.map(([label, ...values], index) => <tr key={index}>
        <th scope="row">{label}</th>{values.map((value, cell) => <td key={cell}>{value}</td>)}
      </tr>)}</tbody>
    </table></div>
  </details>;
}

export const Disclosure = defineComponent({
  name: "Disclosure",
  props: z.object({ title: z.string(), children }),
  description: "Initially collapsed section; use for evidence, excerpts and other optional detail.",
  component: ({ props, renderNode }) => <details className="iui-research-canvas-disclosure">
    <summary>{props.title}</summary>
    <div>{renderNode(props.children)}</div>
  </details>,
});

export const RadarChart = defineComponent({
  name: "RadarChart",
  props: z.object({
    title: z.string(),
    axes: z.array(z.string()).min(3).max(12),
    series: z.array(z.object({ name: z.string(), values: z.array(z.number().nonnegative()).max(12) })).max(8),
    maximum: z.number().positive(),
  }),
  description: "Compare 3–12 normalized axes against a common maximum; one value per axis in each series.",
  component: function RadarView({ props: { title, axes, series, maximum } }) {
    const angle = (index: number) => index / axes.length * 2 * Math.PI - Math.PI / 2;
    const point = (index: number, ratio: number) => [180 + Math.cos(angle(index)) * 88 * ratio, 123 + Math.sin(angle(index)) * 88 * ratio];
    const valid = series.filter(item => item.values.length === axes.length && item.values.every(value => value <= maximum));
    if (!valid.length) return <Figure title={title} />;
    return <Figure title={title} plot={<svg viewBox="0 0 360 246" role="img" aria-label={title}>
      {[0.25, 0.5, 0.75, 1].map(ratio => <polygon key={ratio} points={axes.map((_, index) => point(index, ratio).join(",")).join(" ")} className="iui-research-canvas-grid" />)}
      {axes.map((axis, index) => {
        const [x, y] = point(index, 1);
        const [labelX, labelY] = point(index, 1.18);
        return <g key={index}>
          <line x1={180} y1={123} x2={x} y2={y} className="iui-research-canvas-grid" />
          <text x={labelX} y={labelY} textAnchor="middle" dominantBaseline="middle">{axis.length > 12 ? `${axis.slice(0, 11)}…` : axis}<title>{axis}</title></text>
        </g>;
      })}
      {valid.map((item, index) => <polygon key={index} points={item.values.map((value, axis) => point(axis, value / maximum).join(",")).join(" ")}
        fill={seriesColor(index)} fillOpacity={0.19} stroke={seriesColor(index)} strokeWidth={2}><title>{item.name}</title></polygon>)}
    </svg>}>
      <ul className="iui-research-canvas-legend">{valid.map((item, index) => <li key={index}><i style={{ background: seriesColor(index) }} />{item.name}</li>)}</ul>
      <Values columns={["지표", ...valid.map(item => item.name)]} rows={axes.map((axis, index) => [axis, ...valid.map(item => format(item.values[index]))])} />
    </Figure>;
  },
});

export const WaterfallChart = defineComponent({
  name: "WaterfallChart",
  props: z.object({ title: z.string(), base: z.number(), changes: z.array(datum).max(30), unit: z.string().optional() }),
  description: "Show the cumulative contributions from a starting value to a computed total; changes may contain reactive expressions. Pair with Slider in the same panel for scenarios.",
  component: function WaterfallView({ props: { title, base, changes, unit } }) {
    if (!Number.isFinite(base) || !Array.isArray(changes) || changes.some(item => !item || !Number.isFinite(item.value))) {
      return <Figure title={title}><p role="status">계산에 필요한 값을 기다리고 있습니다.</p></Figure>;
    }
    let total = base;
    const steps = changes.map(({ label, value }) => {
      const start = total;
      total += value;
      return { label, value, start, end: total };
    });
    const bars = [{ label: "기준", value: base, start: 0, end: base }, ...steps, { label: "결과", value: total, start: 0, end: total }];
    const min = Math.min(0, ...bars.flatMap(bar => [bar.start, bar.end]));
    const max = Math.max(0, ...bars.flatMap(bar => [bar.start, bar.end]));
    const y = (value: number) => 155 - (value - min) / (max - min || 1) * 132;
    const width = Math.max(340, bars.length * 72);
    const band = width / bars.length;
    const barWidth = band * 0.55;
    const x = (index: number) => band * (index + 0.5);
    return <Figure title={title} plot={<div className="iui-research-canvas-table-wrap">
      <svg viewBox={`0 0 ${width} 190`} style={{ minWidth: Math.min(width, bars.length * 54) }} role="img" aria-label={title}>
        <line x1={0} x2={width} y1={y(0)} y2={y(0)} className="iui-research-canvas-grid" />
        {bars.map((bar, index) => <g key={index}>
          {index < bars.length - 1 && <line x1={x(index) + barWidth / 2} x2={x(index + 1) - barWidth / 2} y1={y(bar.end)} y2={y(bar.end)} className="iui-research-canvas-grid" strokeDasharray="4 3" />}
          <rect x={x(index) - barWidth / 2} y={Math.min(y(bar.start), y(bar.end))} width={barWidth} height={Math.max(1, Math.abs(y(bar.start) - y(bar.end)))}
            fill={index === 0 || index === bars.length - 1 ? seriesColor(0) : chartColor(chartDirectionToken(bar.value))} rx={2}>
            <title>{bar.label} {format(bar.value, unit)}</title>
          </rect>
          <text x={x(index)} y={177} textAnchor="middle">{bar.label.length > 7 ? `${bar.label.slice(0, 6)}…` : bar.label}</text>
        </g>)}
      </svg>
    </div>}>
      <p>결과 <output>{format(total, unit)}</output></p>
      <Values columns={["요인", "기여", "누적"]} rows={bars.map(bar => [bar.label, format(bar.value, unit), format(bar.end, unit)])} />
    </Figure>;
  },
});

export const Heatmap = defineComponent({
  name: "Heatmap",
  props: z.object({
    title: z.string(),
    columns: z.array(z.string()).min(1).max(30),
    rows: z.array(z.object({ label: z.string(), values: z.array(z.number().nullable()).max(30) })).max(40),
    unit: z.string().optional(),
  }),
  description: "Diverging heatmap with text values and a shared symmetric color scale. Use null for missing values.",
  component: function HeatmapView({ props: { title, columns, rows, unit } }) {
    const max = Math.max(1e-12, ...rows.flatMap(row => row.values.slice(0, columns.length).map(value => Math.abs(value ?? 0))));
    return <Figure title={title} plot={rows.length ? <div className="iui-research-canvas-table-wrap iui-heatmap"><table>
      <thead><tr><th scope="col">구분</th>{columns.map((column, index) => <th scope="col" key={index}>{column}</th>)}</tr></thead>
      <tbody>{rows.map((row, index) => <tr key={index}><th scope="row">{row.label}</th>
        {columns.map((_, column) => {
          const value = row.values[column];
          const strength = value ? Math.round(12 + 32 * Math.abs(value) / max) : 8;
          const token = chartColor(chartDirectionToken(value ?? 0));
          const background = value == null
            ? "var(--chart-surface)"
            : `color-mix(in srgb, ${token} ${strength}%, var(--chart-surface))`;
          return <td key={column} style={{ background }} data-missing={value == null || undefined}>
            {value == null ? <span aria-label="데이터 없음">—</span> : format(value, unit)}
          </td>;
        })}
      </tr>)}</tbody>
    </table></div> : undefined} />;
  },
});

type Datum = z.infer<typeof datum>;
type Tile = { x: number; y: number; w: number; h: number };
function tiles(items: Datum[], box: Tile): (Tile & Datum)[] {
  if (items.length === 1) return [{ ...box, ...items[0] }];
  const total = items.reduce((sum, item) => sum + item.value, 0);
  let split = 1;
  let prefix = items[0].value;
  while (split < items.length - 1 && prefix + items[split].value / 2 <= total / 2) {
    prefix += items[split++].value;
  }
  const ratio = prefix / total;
  const horizontal = box.w >= box.h;
  const before = { ...box, w: horizontal ? box.w * ratio : box.w, h: horizontal ? box.h : box.h * ratio };
  const after = horizontal
    ? { ...box, x: box.x + before.w, w: box.w - before.w }
    : { ...box, y: box.y + before.h, h: box.h - before.h };
  return [...tiles(items.slice(0, split), before), ...tiles(items.slice(split), after)];
}

export const Treemap = defineComponent({
  name: "Treemap",
  props: z.object({ title: z.string(), items: z.array(datum.extend({ value: z.number().nonnegative() })).max(80), unit: z.string().optional() }),
  description: "Compare composition using the area of rectangles; areas are proportional to positive values.",
  component: function TreemapView({ props: { title, items, unit } }) {
    const positive = items.filter(item => item.value > 0).sort((a, b) => b.value - a.value);
    if (!positive.length) return <Figure title={title} />;
    return <Figure title={title} plot={<div className="iui-research-canvas-table-wrap iui-treemap"><svg viewBox="0 0 500 260" role="img" aria-label={title}>
      {tiles(positive, { x: 0, y: 0, w: 500, h: 260 }).map(({ x, y, w, h, label, value }, index) => <g key={index}>
        <rect x={x} y={y} width={w} height={h} fill={`color-mix(in srgb, ${seriesColor(index)} 32%, var(--chart-surface))`} className="iui-research-canvas-tile"><title>{label} {format(value, unit)}</title></rect>
        {w > 64 && h > 29 && <text x={x + 7} y={y + 18}>{label.length * 11 > w - 12 ? `${label.slice(0, Math.floor((w - 22) / 11))}…` : label}</text>}
        {w > 86 && h > 43 && <text x={x + 7} y={y + 34} className="iui-treemap-value">{format(value, unit)}</text>}
      </g>)}
    </svg></div>}>
      <Values columns={["항목", "값"]} rows={items.map(item => [item.label, format(item.value, unit)])} />
    </Figure>;
  },
});

const flow = z.object({ source: z.string().min(1), target: z.string().min(1), value: z.number().positive() });
type Flow = z.infer<typeof flow>;

function sankeyLayout(links: Flow[]) {
  const names = [...new Set(links.flatMap(link => [link.source, link.target]))];
  const levels = new Map<string, number>();
  for (let iteration = 0; iteration < names.length; iteration++) {
    for (const name of names) {
      const incoming = links.filter(link => link.target === name);
      if (!levels.has(name) && incoming.every(link => levels.has(link.source))) {
        levels.set(name, Math.max(-1, ...incoming.map(link => levels.get(link.source)!)) + 1);
      }
    }
    if (levels.size === names.length) break;
  }
  if (levels.size !== names.length) return null;
  const columns = Array.from({ length: Math.max(...levels.values()) + 1 }, (_, index) =>
    names.filter(name => levels.get(name) === index).map(name => {
      const inbound = links.filter(link => link.target === name).reduce((sum, link) => sum + link.value, 0);
      const outbound = links.filter(link => link.source === name).reduce((sum, link) => sum + link.value, 0);
      return { name, weight: Math.max(inbound, outbound) };
    }));
  const labelGutter = 134;
  const width = Math.max(560, labelGutter * 2 + (columns.length - 1) * 190);
  const height = Math.max(225, Math.max(...columns.map(column => column.length)) * 26);
  const gap = 18;
  const scale = Math.min(...columns.map(column =>
    (height - 28 - (column.length - 1) * gap) / column.reduce((sum, node) => sum + node.weight, 0)));
  const nodes = columns.flatMap((column, index) => {
    const stackHeight = column.reduce((sum, node) => sum + node.weight * scale, (column.length - 1) * gap);
    let y = (height - stackHeight) / 2;
    const x = labelGutter + index / Math.max(1, columns.length - 1) * (width - labelGutter * 2);
    return column.map(node => {
      const top = y;
      const size = node.weight * scale;
      y += size + gap;
      return { ...node, x, y: top, size, inY: top, outY: top, color: names.indexOf(node.name), right: index === columns.length - 1 };
    });
  });
  const byName = new Map(nodes.map(node => [node.name, node]));
  const ribbons = links.map(link => {
    const source = byName.get(link.source)!;
    const target = byName.get(link.target)!;
    const thickness = link.value * scale;
    const startY = source.outY + thickness / 2;
    const endY = target.inY + thickness / 2;
    source.outY += thickness;
    target.inY += thickness;
    const startX = source.x + 5;
    const endX = target.x - 5;
    const middle = (startX + endX) / 2;
    return { ...link, thickness, color: source.color, path: `M${startX},${startY} C${middle},${startY} ${middle},${endY} ${endX},${endY}` };
  });
  return { nodes, ribbons, width, height };
}

export const SankeyDiagram = defineComponent({
  name: "SankeyDiagram",
  props: z.object({ title: z.string(), links: z.array(flow).max(48), unit: z.string().optional() }),
  description: "Show positive flows from source to target. Use directed acyclic links and a common unit; line width is proportional to the flow.",
  component: function SankeyView({ props: { title, links, unit } }) {
    if (!links.length) return <Figure title={title} />;
    const layout = sankeyLayout(links);
    return <Figure title={title} plot={layout ? <div className="iui-research-canvas-table-wrap iui-sankey"><svg role="img" aria-label={title}
      viewBox={`0 0 ${layout.width} ${layout.height}`} style={{ minWidth: Math.max(310, layout.width * 0.84) }}>
      {layout.ribbons.map((link, index) => <path key={index} d={link.path} strokeWidth={link.thickness} stroke={seriesColor(link.color)} strokeOpacity={0.58} fill="none">
        <title>{link.source} → {link.target} {format(link.value, unit)}</title>
      </path>)}
      {layout.nodes.map(node => <g key={node.name}>
        <rect x={node.x - 5} y={node.y} width={10} height={node.size} rx={2} fill={seriesColor(node.color)}>
          <title>{node.name} {format(node.weight, unit)}</title>
        </rect>
        <text x={node.x + (node.right ? 9 : -9)} y={node.y + node.size / 2} textAnchor={node.right ? "start" : "end"} dominantBaseline="middle">
          {node.name.length > 11 ? `${node.name.slice(0, 10)}…` : node.name}<title>{node.name}</title>
        </text>
      </g>)}
    </svg></div> : <p>순환하는 흐름의 금액은 아래 표에서 확인할 수 있습니다.</p>}>
      <Values columns={["출발", "도착", "값"]} rows={links.map(link => [link.source, link.target, format(link.value, unit)])} />
    </Figure>;
  },
});

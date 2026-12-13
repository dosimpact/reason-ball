import { Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { CHART_COLOR_TOKENS } from "@/shared/lib/openui-palette";
import "./color-palette.css";

const foundations = ["alabaster-grey", "mint-cream", "steel-blue", "sandy-brown", "soft-linen"];
const statuses = ["info", "success", "warning", "danger", "purple", "pink"];
const neutrals = ["ink", "muted", "faint", "canvas", "surface", "surface-strong", "border"];
const chartParts = ["surface", "text", "axis", "grid", "hover"];

const palettes = [
  { title: "기준색", colors: foundations.map(name => ({ name: `--iui-${name}`, variable: `--iui-${name}` })) },
  { title: "차트 계열", colors: CHART_COLOR_TOKENS.filter(token => /^chart-\d+$/.test(token))
    .map(token => ({ name: token.replace("-", ""), variable: `--iui-${token}` })) },
  { title: "상승·하락·보합", colors: CHART_COLOR_TOKENS.filter(token => !/^chart-\d+$/.test(token))
    .map(name => ({ name, variable: `--iui-${name}` })) },
  { title: "상태·장식", colors: statuses.map(name => ({ name, variable: `--iui-${name}` })) },
  { title: "텍스트·배경", colors: neutrals.map(name => ({ name, variable: `--iui-${name}` })) },
  { title: "상태 배경", colors: statuses.map(name => ({ name: `--iui-${name}-soft`, variable: `--iui-${name}-soft` })) },
  { title: "차트 배경·축", colors: chartParts.map(name => ({ name: `--chart-${name}`, variable: `--chart-${name}` })) },
];

export function filterPalettes(query: string) {
  return palettes.map(group => ({
    ...group,
    colors: group.colors.filter(({ name, variable }) => `${group.title} ${name} ${variable}`.includes(query)),
  })).filter(group => group.colors.length);
}

// Resolve color-mix and alpha in the browser, including nested Storybook themes.
function readPalette(root: HTMLElement) {
  const style = getComputedStyle(root);
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  const result: Record<string, string> = {};
  for (const { colors } of palettes) {
    for (const { variable } of colors) {
      const value = style.getPropertyValue(variable).trim();
      if (!context || !CSS.supports("color", value)) continue;
      context.clearRect(0, 0, 1, 1);
      context.fillStyle = value;
      context.fillRect(0, 0, 1, 1);
      const bytes = context.getImageData(0, 0, 1, 1).data;
      result[variable] = "#" + Array.from(bytes.slice(0, bytes[3] === 255 ? 3 : 4),
        channel => channel.toString(16).padStart(2, "0")).join("").toUpperCase();
    }
  }
  return result;
}

export function ColorPalette({ groups, theme, notify }: {
  groups: typeof palettes; theme: string; notify: (message: string) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const [hex, setHex] = useState<Record<string, string>>({});
  useEffect(() => {
    if (root.current) setHex(readPalette(root.current));
  }, [theme]);

  async function copy(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      notify(`${value} 복사됨`);
    } catch {
      notify("복사할 수 없습니다. 브라우저의 클립보드 권한을 확인하세요.");
    }
  }

  return <div ref={root} className="catalog-colors">
    <div className="story-heading">
      <h2>Colors</h2>
      <p>이름이나 HEX 값을 눌러 복사하세요. <code>--</code>로 시작하는 이름은 CSS 변수입니다.</p>
    </div>
    {groups.map(({ title, colors }) => <section key={title} id={`palette-${title}`} aria-label={title}>
      <h3>{title}</h3>
      <ul>{colors.map(({ name, variable }) => <li key={variable}>
        <div className="palette-swatch" style={{ backgroundColor: `var(${variable})` }} />
        <button type="button" onClick={() => copy(name)} aria-label={`${name} 이름 복사`}>{name}<Copy /></button>
        <button type="button" onClick={() => copy(hex[variable])} disabled={!hex[variable]}
          aria-label={`${name} HEX 복사`}>{hex[variable] ?? "…"}<Copy /></button>
      </li>)}</ul>
    </section>)}
    {groups.length > 0 && <section aria-label="OpenUI Lang 예제">
      <h3>OpenUI Lang</h3>
      <pre>root = Col([Text("매출", "md", "chart1"), Text("영업이익", "md", "success")]);</pre>
    </section>}
  </div>;
}

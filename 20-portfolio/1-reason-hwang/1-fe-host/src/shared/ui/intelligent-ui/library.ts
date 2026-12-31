import { createLibrary, type PromptOptions } from "@openuidev/react-lang";
import { financialSeriesPromptExamples } from "./components/financial/series-chart-examples";
import { financialPromptExamples } from "./components/financial/prompt-examples";
import { actions } from "./actions";
import { functions } from "@/shared/lib/openui-functions";
import { CHART_COLOR_NAMES } from "@/shared/lib/openui-palette";
import "./components/theme.css";
import "./components/components.css";
import "./components/map/map.css";
import "./components/research-canvas/research-canvas.css";
import { RadarChart, WaterfallChart, SankeyDiagram, Heatmap, Treemap, FlowGraph } from "./components/research-canvas/charts";
import { LegacyDeskData, ResearchCanvasData } from "./components/research-canvas/data";
import { ResearchCanvasRsi } from "./components/research-canvas/rsi";
import { SymbolSearch } from "./components/research-canvas/symbol-search";
import { svgPaletteExamples } from "./svg-examples";
import { researchCanvasPromptExamples } from "./research-canvas-examples";
import { CanvasGrid, LegacyCanvasItem } from "./components/canvas-item/canvas-item";
import { FinancialSeriesChart } from "./components/financial/series-chart/financial-series-chart";
import { IndicatorControls } from "./components/financial/indicator-controls";
import { FinancialChart, FinancialChartPlot, FinancialChartSummary, FinancialChartMetadata } from "./components/financial/financial-chart";
import { Chart } from "./components/chart";
import { Carousel, Celebration, Code, Flashcard, MathBlock, Popover, Quote, YouTube } from "./components/extra";
import {
  Button,
  Checkbox,
  DatePicker,
  IconButton,
  Input,
  Pressable,
  RadioGroup,
  SegmentedControl,
  Select,
  Slider,
  TextArea,
  Timer,
} from "./components/controls";
import { RichTextEditor } from "./components/rich-text-editor";
import { HtmlView } from "./components/html-view";
import { Box, Card, Col, Divider, Form, Grid, Row, Spacer } from "./components/layout";
import { MapMarker, MapView } from "./components/map/map";
import { Icon, Image, SearchImage } from "./components/media";
import { svgComponents } from "./components/svg";
import { Table } from "./components/table";
import { Badge, Caption, Label, Link, List, ListItem, Markdown, Text, Title } from "./components/text";

/**
 * Primitives the model arranges itself, plus a few widgets for what a model
 * cannot draw (a street map, a sandboxed HTML page). Layout is never fixed here.
 * Generic @functions let a page compute with its own state, so an answer can be
 * a working tool rather than a form sent back to the assistant.
 */
export const library = createLibrary({
  root: "Col",
  components: [
    Col, Row, Box, Grid, Card, Carousel, Popover, Divider, Spacer,
    Title, Text, Caption, Label, Badge, Link, List, ListItem, Markdown, Quote, Code, MathBlock,
    Button, IconButton, Pressable, Input, TextArea, RichTextEditor, Select, SegmentedControl, Slider, Checkbox, RadioGroup, DatePicker, Timer, Form,
    SearchImage, Image, Icon, Table, Chart, FinancialSeriesChart, FinancialChartPlot, IndicatorControls, MapView, MapMarker, YouTube,
    RadarChart, WaterfallChart, SankeyDiagram, Heatmap, Treemap, FlowGraph, SymbolSearch, ResearchCanvasData, ResearchCanvasRsi, LegacyDeskData,
    Flashcard, Celebration,
    ...svgComponents, HtmlView,
  ],
  functions,
  actions,
  componentGroups: [
    {
      name: "Layout",
      components: ["Col", "Row", "Box", "Grid", "Card", "Carousel", "Popover", "Divider", "Spacer"],
      notes: [
        '- gap and padding count 4px steps. Length is px or a CSS length like "50%". Radius is "sm", "md", "lg", "xl", "full" or px.',
        '- For Color, use "ink", "muted", "faint", "canvas", "surface", "surface-strong" or "border" for neutral surfaces and text. Use "info", "success", "warning" and "danger" for status. "purple" and "pink" are decorative accents. Status backgrounds use soft tints.',
        `- Use "${CHART_COLOR_NAMES[0]}" through "${CHART_COLOR_NAMES.at(-1)}" to distinguish chart series. Use "chart-up", "chart-down" and "chart-neutral" for direction. Box and Pressable backgrounds and Title, Text, Caption and Icon colors only accept the listed Color tokens. CSS colors and @MixColor results are allowed only for SVG paint.`,
      ],
    },
    { name: "Text", components: ["Title", "Text", "Caption", "Label", "Badge", "Link", "List", "ListItem", "Markdown", "Quote", "Code", "Math"] },
    {
      name: "Inputs",
      components: ["Button", "IconButton", "Pressable", "Input", "TextArea", "RichTextEditor", "Select", "SegmentedControl", "Slider", "Checkbox", "RadioGroup", "DatePicker", "Timer", "Form"],
      notes: [
        "- An input's first argument is its value, usually a $variable that other statements read.",
        '- Use RichTextEditor for directly editable documents. Declare a dedicated $binding with a native object, for example $report = {type: "doc", content: [{type: "heading", attrs: {level: 3}, content: [{type: "text", text: "Summary"}]}, {type: "paragraph", content: [{type: "text", text: "Key result", marks: [{type: "bold"}]}]}]}; then report = RichTextEditor($report, "Report"). For narrative blocks in the Research Canvas use RichTextEditor so the user can edit the document. Use Markdown for static or chat prose.',
        '- Every input either changes something shown on the page, or sits in a Form whose submit Button sends a short first-person @ToAssistant ("Help me choose a bike"); the form values go with it. No dead inputs.',
      ],
    },
    { name: "Media and data", components: ["SearchImage", "Image", "Icon", "Table", "Chart", "Map", "MapMarker", "YouTube"], notes: [
      '- Use Chart for ordinary comparisons and trends, including single-metric bars and short mixed charts. On a bar chart, configure lineSeries for overlays and secondaryAxis if the series use different units. Null marks a missing value.',
    ] },
    { name: "Canvas", components: ["FinancialSeriesChart", "FinancialChartPlot", "IndicatorControls", "RadarChart", "WaterfallChart", "SankeyDiagram", "FlowGraph", "Heatmap", "Treemap", "SymbolSearch", "ResearchCanvasData", "ResearchCanvasRsi"], notes: [
      '- Use FinancialSeriesChart only for complex series with at least 10 distinct dates with verified values. OHLC, mixed chart types, different axes, baselines, markers or reference lines qualify as complex. Use Chart for simple trends or fewer than 10 observed dates. Whitespace, duplicated dates across series and invented values do not increase the count.',
      '- FinancialChartPlot draws a verified technical analysis snapshot with price, volume and indicator panes. Fetch it with data = Query("technical_analysis_chart", {ticker: $ticker, interval: $interval, count: $count, indicators: "SMA,RSI,MACD"}, {bars: [], status: "loading"}). The Host uses ordinary charts if fewer than 10 completed bars are available.',
      '- For v2 multi-instance indicators use catalog = Query("technical_analysis_catalog", {}, null) and chart = Query("technical_analysis_chart", {ticker: $ticker, interval: $interval, count: $count, schema_version: 2, instances: $chart_instances}, {bars: [], status: "loading"}). Use IndicatorControls($chart_instances, catalog) with that same binding. Use independent chart instance bindings for each pinnable panel.',
      '- Group Query-backed data with labelled reactive fields and Button("데이터 새로고침", Action([@Run(queryStatement)])) in a Col.',
      '- Query(tool, args, default, seconds) re-runs when reactive args change. Omit seconds or use 0 for historical answers. Explicit live mode may use 30 seconds only for the active latest answer. Price and all indicators must come from the same returned snapshot.',
      '- Use ResearchCanvasData("sec", result) or ResearchCanvasData("fred", result) with verified connector observations from Query("research_canvas_sec", ...) or Query("research_canvas_fred", ...). Preserve source, as-of date and units.',
      "- Use a common normalized scale on RadarChart, actual values and units in WaterfallChart, SankeyDiagram and Treemap, and null for missing Heatmap values. SankeyDiagram links must be acyclic.",
      "- Use FlowGraph(title, nodes, edges, layout) for cyclic or multi-sector node-and-edge flow diagrams, transmission mechanisms, and mixed-unit indicator relationships (such as a 5-sector macroeconomic circular flow). Use layout \"layered\" for grouped pipelines with feedback arcs or \"circular\" for ring/hub-and-spoke loops.",
      "- Keep a scenario Slider and the reactive WaterfallChart together in one Card. Mark scenario calculations as assumptions and distinguish them from observed values.",
      "- For SymbolSearch bind the selected ticker to a reactive string and use it as the ticker for connected queries. Provide only known ticker/company pairs; an empty list uses the Research Canvas host's live company search when available.",
    ] },
    { name: "Play", components: ["Flashcard", "Celebration"] },
    { name: "Drawing", components: ["Svg", "G", "Circle", "Ellipse", "Rect", "Line", "Path", "Polyline", "Polygon", "SvgText", "HtmlView"],
      notes: ['- Prefer theme-aware Color tokens for SVG fill, stroke and labels. Use chart1 through chart8 for categories, chart-up, chart-down and chart-neutral for direction, and ink for text.'],
    },
  ],
});

// Saved programs can still render retired constructors. New composition uses the public library.
const legacyFinancialComponents = [FinancialChart, FinancialChartSummary];
export const legacyFinancialLibrary = library.extend({ components: { add: legacyFinancialComponents } });
export const runtimeLibrary = library.extend({
  components: { add: [CanvasGrid, LegacyCanvasItem, ...legacyFinancialComponents, FinancialChartMetadata] },
});

/** openui generate discovers this export and passes it to library.prompt(). */
export const promptOptions: PromptOptions = {
  toolCalls: true,
  bindings: true,
  examples: [...financialSeriesPromptExamples, ...financialPromptExamples, ...researchCanvasPromptExamples, ...svgPaletteExamples.map(example => example.code)],
  additionalRules: [
    "Basic controls and data surfaces use the Host shadcn UI primitives. Keep the existing OpenUI names and arguments: Button and IconButton support canonical shadcn variants default/secondary/destructive/outline/ghost/link; solid/soft and size md remain backward-compatible aliases. Badge accepts an optional fourth canonical variant argument, which takes precedence over semantic color. SegmentedControl uses a single-selection ToggleGroup and keeps a nonempty selected value. Card composes CardContent, Popover uses the shadcn trigger composition, and Code uses CodeBlock. Do not emit shadcn React imports, JSX, raw class names, or invent new OpenUI components. Continue using reactive fields, actions and Form bindings as declared in this catalog.",
    "Use Title, Caption, Text, Link or Table for indicator summaries and data provenance. When including editable v2 indicators, pass the chart Query’s reactive instances binding and a verified indicator catalog to IndicatorControls.",
    "Examples illustrate syntax, not required layouts or evidence. Replace sample identifiers, dates, tickers and numbers with supplied data. Choose the components and layout appropriate to the question.",
    "Use ordinary Chart for simple visuals and fewer than 10 observations, including quarter and annual filing comparisons. Keep real financial data points and source units. For complex technical analysis use Query-backed FinancialChartPlot with the supplied request. Keep each Query, labelled controls and manual refresh together in one Col. Preserve requested indicator IDs and parameters.",
    "For TA-Lib use supplied bounded output points, dates, nulls, units, errors and warnings. Pattern codes are not probabilities. A UI example never supplies real market evidence.",
  ],
};

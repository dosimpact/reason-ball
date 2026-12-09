import spec from "./system-prompt.spec.json";

const { schema } = spec;
const plot = schema.$defs.FinancialChartPlot;
const settings = schema.$defs.QueryPanel.properties;
const children = schema.$defs.Col.properties.children;

function savedComponent(properties: Record<string, object>, required: string[]) {
  return { type: "object", properties, required, additionalProperties: false };
}

// Saved canvas programs may contain these constructors from the former catalog.
// Reuse the current property schemas shared with FinancialChartPlot and QueryPanel.
const savedComponents = {
  CanvasItem: savedComponent({ id: { type: "string", minLength: 1 }, title: { type: "string", minLength: 1 }, children }, ["id", "title", "children"]),
  FinancialChart: savedComponent({ snapshot: plot.properties.snapshot }, ["snapshot"]),
  FinancialChartSummary: savedComponent({ snapshot: plot.properties.snapshot, visibilityKey: plot.properties.visibilityKey }, ["snapshot"]),
  FinancialChartMetadata: savedComponent({ snapshot: plot.properties.snapshot }, ["snapshot"]),
  IndicatorControls: savedComponent({ value: settings.instanceValue, catalog: settings.indicatorCatalog }, ["value", "catalog"]),
};

const savedNames = Object.keys(savedComponents);
export const savedOpenuiSchema = {
  ...schema,
  properties: {
    ...schema.properties,
    ...Object.fromEntries(savedNames.map(name => [name, { $ref: `#/$defs/${name}` }])),
  },
  required: [...schema.required, ...savedNames],
  $defs: { ...schema.$defs, ...savedComponents },
};

// Only the canvas rendering projection may emit this adapter. AI/stored programs
// are validated with savedOpenuiSchema and cannot author runtime grid wrappers.
export const runtimeOpenuiSchema = {
  ...savedOpenuiSchema,
  properties: { ...savedOpenuiSchema.properties, CanvasGrid: { $ref: "#/$defs/CanvasGrid" } },
  required: [...savedOpenuiSchema.required, "CanvasGrid"],
  $defs: { ...savedOpenuiSchema.$defs, CanvasGrid: savedComponent({
    ids: { type: "array", items: { type: "string" } },
    children,
  }, ["ids", "children"]) },
};

import spec from "./system-prompt.spec.json";

const { schema } = spec;
const plot = schema.$defs.FinancialChartPlot;
const settings = schema.$defs.QueryPanel.properties;

function savedComponent(properties: Record<string, object>, required: string[]) {
  return { type: "object", properties, required, additionalProperties: false };
}

// Saved canvas programs may contain these constructors from the former catalog.
// Reuse the current property schemas shared with FinancialChartPlot and QueryPanel.
const savedComponents = {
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

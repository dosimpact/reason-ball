export type SimulationVariable = {
  key: string;
  label: string;
  sign: 1 | -1;
  initialWeight: number;
};

export type SimulationInputs = Record<string, number | undefined>;

export function simulate(
  variables: SimulationVariable[],
  enabled: Record<string, boolean>,
  weights: Record<string, number>,
  values: SimulationInputs,
) {
  const active = variables.filter(
    variable => enabled[variable.key] && (weights[variable.key] ?? 0) > 0,
  );
  const total = active.reduce((sum, variable) => sum + (weights[variable.key] ?? 0), 0);
  const missing = active.filter(
    variable => typeof values[variable.key] !== "number" || !Number.isFinite(values[variable.key]),
  );
  if (!active.length || total <= 0 || missing.length) {
    return {
      score: null,
      total,
      missing: missing.map(variable => variable.label),
      contributions: {} as Record<string, number>,
    };
  }
  const contributions = Object.fromEntries(
    active.map(variable => [
      variable.key,
      2 * (weights[variable.key] / total) * variable.sign * values[variable.key]!,
    ]),
  );
  return {
    score: Object.values(contributions).reduce((sum, value) => sum + value, 0),
    total,
    missing: [] as string[],
    contributions,
  };
}

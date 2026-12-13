export function localDevToolsEnabled(environment = process.env.NODE_ENV): boolean {
  return environment === "development";
}

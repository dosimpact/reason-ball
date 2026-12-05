function protocolOf(value: string): string | null {
  try {
    return new URL(value.trim()).protocol;
  } catch {
    return null;
  }
}

/** An absolute http(s) URL, or null. Relative URLs would resolve against this app. */
export function webUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const protocol = protocolOf(value);
  return protocol === "http:" || protocol === "https:" ? value.trim() : null;
}

const SEC_PILOT_EVIDENCE_PATH = "/api/fastapi-langgraph/research-canvas/data/sec-pilot-evidence";

/** Model-written document links may also open the same-origin SEC pilot evidence reader. */
export function documentLinkUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const href = value.trim();
  if (!href.startsWith(SEC_PILOT_EVIDENCE_PATH + "?")) return webUrl(href);
  const args = new URLSearchParams(href.slice(SEC_PILOT_EVIDENCE_PATH.length + 1));
  const generation = args.get("generationId");
  const evidence = args.get("evidenceId");
  if (
    !generation || !/^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$/.test(generation)
    || !evidence || !/^[A-Za-z0-9:._-]{1,1024}$/.test(evidence)
    || !evidence.startsWith("sec-pilot:" + generation + ":")
  ) return null;
  const canonical = SEC_PILOT_EVIDENCE_PATH + "?generationId=" + generation + "&evidenceId=" + encodeURIComponent(evidence);
  return href === canonical ? canonical : null;
}

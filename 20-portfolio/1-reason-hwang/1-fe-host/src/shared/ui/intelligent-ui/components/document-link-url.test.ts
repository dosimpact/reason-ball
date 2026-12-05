import { describe, expect, it } from "vitest";
import { documentLinkUrl, webUrl } from "@/shared/lib/web-url";

describe("documentLinkUrl", () => {
  const path = "/api/fastapi-langgraph/research-canvas/data/sec-pilot-evidence";
  const evidence = path + "?generationId=pilot-2&evidenceId=sec-pilot%3Apilot-2%3Aitem_1A";

  it("allows the exact same-origin SEC evidence path for document links only", () => {
    expect(documentLinkUrl(evidence)).toBe(evidence);
    expect(documentLinkUrl("https://www.sec.gov/Archives/a.htm")).toBe("https://www.sec.gov/Archives/a.htm");
    expect(webUrl(evidence)).toBeNull();
  });

  it("rejects path, generation, control-character and query injection", () => {
    for (const value of [
      "/api/unrelated", "javascript:alert(1)", "//example.org" + evidence,
      evidence.replace("pilot-2&evidenceId", "pilot-3&evidenceId"),
      evidence.replace("item_1A", "item_%0A1A"),
      evidence.replace("item_1A", "item_1A%26x%3D1"),
      evidence + "&generationId=pilot-2", evidence + "#fragment",
      evidence.replace("sec-pilot-evidence", "sec-pilot-evidence/../other"),
    ]) expect(documentLinkUrl(value)).toBeNull();
  });
});

import { NextRequest, NextResponse } from "next/server";
import { createParser } from "@openuidev/lang-core";
import { OpenuiSystemPromptSpec as spec, savedOpenuiSchema } from "@/shared/config";
import { processResearchCanvasDraft, validateCanvasBlockStructure } from "@/_pages/research-canvas";
import { MAX_RESEARCH_CANVAS_PROGRAM_LENGTH } from "@/shared/lib/research-canvas-snapshot";

export const runtime = "nodejs";
export async function POST(request: NextRequest) {
  const body = await request.json().catch(() => null);
  if (body?.researchCanvasDraft !== undefined) {
    try {
      return NextResponse.json({ document: processResearchCanvasDraft(body.researchCanvasDraft) });
    } catch (error) {
      return NextResponse.json({ errors: [error instanceof Error ? error.message : "Invalid Research Canvas draft"] }, { status: 422 });
    }
  }
  const maxLength = body?.researchCanvas === true ? MAX_RESEARCH_CANVAS_PROGRAM_LENGTH : 60000;
  if (typeof body?.program !== "string" || body.program.length > maxLength || !body.program.trim()) {
    return NextResponse.json({ valid: false, errors: [`program must contain 1–${maxLength} characters`] }, { status: 422 });
  }
  try {
    const parser = createParser(body.researchCanvas === true ? savedOpenuiSchema : spec.schema, spec.root);
    const parsed = parser.parse(body.program);
    const errors = [...parsed.meta.errors, ...parsed.meta.unresolved].map(error => String(typeof error === "string" ? error : JSON.stringify(error))).slice(0, 12);
    if (!parsed.root) errors.push("Missing root component");
    if (parsed.meta.incomplete) errors.push("Incomplete program");
    if (body.researchCanvas === true && !errors.length) {
      try {
        validateCanvasBlockStructure(body.program);
      } catch (error) {
        errors.push(error instanceof Error ? error.message : "Invalid Research Canvas block structure");
      }
    }
    return NextResponse.json({ valid: errors.length === 0, errors });
  } catch {
    return NextResponse.json({ valid: false, errors: ["Unable to parse OpenUI program"] });
  }
}

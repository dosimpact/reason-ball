import { z } from "zod/v4";

const text = z.object({
  type: z.literal("text"),
  text: z.string().min(1),
  marks: z.array(z.object({ type: z.literal("bold") })).optional(),
});
const blocks = z.discriminatedUnion("type", [
  z.object({ type: z.literal("heading"), attrs: z.object({ level: z.literal(3) }), content: z.array(text).optional() }),
  z.object({ type: z.literal("paragraph"), content: z.array(text).optional() }),
]);
export const richTextDocumentSchema = z.object({
  type: z.literal("doc"),
  content: z.array(blocks).optional(),
});

import { z } from "zod/v4";
import { documentLinkUrl } from "./web-url";

export const richTextHeadingLevels = [1, 2, 3] as const;

const text = z.object({
  type: z.literal("text"),
  text: z.string().min(1),
  marks: z.array(z.discriminatedUnion("type", [
    z.object({ type: z.literal("bold") }),
    z.object({ type: z.literal("italic") }),
    z.object({ type: z.literal("link"), attrs: z.object({ href: z.string().trim().refine(value => documentLinkUrl(value) !== null) }) }),
  ])).optional(),
});
const paragraph = z.object({ type: z.literal("paragraph"), content: z.array(text).optional() });
const heading = z.object({
  type: z.literal("heading"),
  attrs: z.object({ level: z.literal(richTextHeadingLevels) }),
  content: z.array(text).optional(),
});
const tableCell = z.object({ type: z.literal(["tableHeader", "tableCell"]), content: z.array(paragraph).min(1) });
const tableRow = z.object({ type: z.literal("tableRow"), content: z.array(tableCell).min(1) });
const table = z.object({ type: z.literal("table"), content: z.array(tableRow).min(1) });

export const richTextDocumentSchema = z.object({
  type: z.literal("doc"),
  content: z.array(z.discriminatedUnion("type", [paragraph, heading, table])).optional(),
});

export type RichTextDocument = z.infer<typeof richTextDocumentSchema>;

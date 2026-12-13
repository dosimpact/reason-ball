"use client";

import { defineComponent, reactive, tagSchemaId, useIsStreaming, useStateField } from "@openuidev/react-lang";
import { Bold } from "@tiptap/extension-bold";
import { Document } from "@tiptap/extension-document";
import { Heading } from "@tiptap/extension-heading";
import { Italic } from "@tiptap/extension-italic";
import { Link } from "@tiptap/extension-link";
import { Paragraph } from "@tiptap/extension-paragraph";
import { TableCell, TableHeader, TableKit } from "@tiptap/extension-table";
import { Text } from "@tiptap/extension-text";
import { UndoRedo } from "@tiptap/extensions";
import { EditorContent, useEditor } from "@tiptap/react";
import { useContext, useEffect, useId, useMemo } from "react";
import { z } from "zod/v4";
import { richTextDocumentSchema, richTextHeadingLevels } from "@/shared/lib/rich-text-document";
import { documentLinkUrl } from "@/shared/lib/web-url";
import { OpenUIInteractionContext } from "./interaction-context";
import { normalizeRichTextTables, richTextFromMarkdown } from "./rich-text-markdown";

const richTextInput = z.union([richTextDocumentSchema, z.string()]);
tagSchemaId(richTextInput, "RichTextDocument");

const extensions = [
  Document, Paragraph, Text, Heading.configure({ levels: [...richTextHeadingLevels] }), Bold, Italic,
  Link.configure({
    autolink: false,
    linkOnPaste: false,
    isAllowedUri: value => documentLinkUrl(value) !== null,
    HTMLAttributes: { class: "iui-link", target: "_blank", rel: "noopener noreferrer" },
  }),
  TableKit.configure({
    table: { renderWrapper: true, HTMLAttributes: { class: "iui-table" } },
    tableCell: false,
    tableHeader: false,
  }),
  TableCell.extend({ content: "paragraph+" }),
  TableHeader.extend({ content: "paragraph+" }),
  UndoRedo,
];
const emptyDocument = { type: "doc", content: [{ type: "paragraph" }] };

export const RichTextEditor = defineComponent({
  name: "RichTextEditor",
  props: z.object({
    value: reactive(richTextInput),
    label: z.string().optional(),
  }),
  description: "Editable rich text bound to a native Tiptap JSON document. Use a dedicated $binding with type doc and content blocks of type paragraph, heading (attrs.level 1, 2 or 3), or table (tableRow > tableHeader or tableCell > paragraph). Use text nodes with bold, italic or link marks. Link marks specify attrs.href.",
  component: function RichTextEditorView({ props, statementId }) {
    const id = useId();
    const field = useStateField(statementId || id, props.value);
    const { readOnly } = useContext(OpenUIInteractionContext);
    const streaming = useIsStreaming();
    const editable = !readOnly && !streaming && field.isReactive;
    const content = useMemo(() => {
      const native = richTextDocumentSchema.safeParse(field.value).data;
      const document = typeof field.value === "string" ? richTextFromMarkdown(field.value) : native && normalizeRichTextTables(native);
      return document?.content?.length ? document : emptyDocument;
    }, [field.value]);
    const label = props.label || "문서 편집";

    const editor = useEditor({
      extensions,
      content,
      immediatelyRender: false,
      editable,
      editorProps: { attributes: {
        role: "textbox", "aria-label": label, "aria-multiline": "true", "aria-readonly": String(!editable),
      } },
      onUpdate: ({ editor: current }) => {
        if (!editable) return;
        const document = richTextDocumentSchema.safeParse(current.getJSON());
        if (document.success) field.setValue(document.data);
      },
    });
    useEffect(() => {
      if (!editor) return;
      editor.setEditable(editable, false);
    }, [editor, editable]);

    // Compare serialized values so updates from this editor leave the caret in place.
    const serializedContent = JSON.stringify(content);
    useEffect(() => {
      if (!editor || JSON.stringify(richTextDocumentSchema.safeParse(editor.getJSON()).data) === serializedContent) return;
      editor.chain()
        .setMeta("addToHistory", false)
        .setContent(JSON.parse(serializedContent), { emitUpdate: false })
        .run();
    }, [editor, serializedContent]);

    return <div data-openui-component="RichTextEditor" className="iui-rich-text">
      <EditorContent className="iui-rich-text-content" editor={editor} />
    </div>;
  },
});

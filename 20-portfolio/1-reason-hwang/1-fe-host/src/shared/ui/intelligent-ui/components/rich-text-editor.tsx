"use client";

import { defineComponent, reactive, tagSchemaId, useIsStreaming, useStateField } from "@openuidev/react-lang";
import { Bold } from "@tiptap/extension-bold";
import { Document } from "@tiptap/extension-document";
import { Heading } from "@tiptap/extension-heading";
import { Paragraph } from "@tiptap/extension-paragraph";
import { Text } from "@tiptap/extension-text";
import { UndoRedo } from "@tiptap/extensions";
import { EditorContent, useEditor, useEditorState } from "@tiptap/react";
import { createContext, useContext, useEffect, useId, useMemo } from "react";
import { z } from "zod/v4";
import { richTextDocumentSchema } from "@/shared/lib/rich-text-document";
import { Button } from "@/shared/ui/button";

tagSchemaId(richTextDocumentSchema, "RichTextDocument");

const extensions = [Document, Paragraph, Text, Heading.configure({ levels: [3] }), Bold, UndoRedo];
const emptyDocument = { type: "doc", content: [{ type: "paragraph" }] };

export const RichTextReadOnlyContext = createContext(false);

export const RichTextEditor = defineComponent({
  name: "RichTextEditor",
  props: z.object({
    value: reactive(richTextDocumentSchema),
    label: z.string().optional(),
  }),
  description: "Editable rich text bound to a native Tiptap JSON document. Use a dedicated $binding with type doc and content blocks of type heading (attrs: {level: 3}) or paragraph. Each block may contain text nodes, and text nodes may have marks: [{type: \"bold\"}].",
  component: function RichTextEditorView({ props, statementId }) {
    const id = useId();
    const field = useStateField(statementId || id, props.value);
    const readOnly = useContext(RichTextReadOnlyContext);
    const streaming = useIsStreaming();
    const editable = !readOnly && !streaming && field.isReactive;
    const content = useMemo(() => {
      const document = richTextDocumentSchema.safeParse(field.value).data;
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
    const active = useEditorState({
      editor,
      selector: ({ editor: current }) => ({
        heading: current?.isActive("heading", { level: 3 }) ?? false,
        paragraph: current?.isActive("paragraph") ?? false,
        bold: current?.isActive("bold") ?? false,
      }),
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

    return <div className="iui-rich-text">
      {editor && editable && <div className="iui-rich-text-toolbar" role="group" aria-label="문서 서식" onMouseDown={event => event.preventDefault()}>
        <Button type="button" size="sm" variant="ghost" aria-pressed={active?.heading}
          onClick={() => editor.chain().focus().setHeading({ level: 3 }).run()}>제목 3</Button>
        <Button type="button" size="sm" variant="ghost" aria-pressed={active?.paragraph}
          onClick={() => editor.chain().focus().setParagraph().run()}>본문</Button>
        <Button type="button" size="sm" variant="ghost" aria-pressed={active?.bold}
          onClick={() => editor.chain().focus().toggleBold().run()}>굵게</Button>
      </div>}
      <EditorContent className="iui-rich-text-content" editor={editor} />
    </div>;
  },
});

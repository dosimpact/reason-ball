import type { CanvasItemDescriptor } from "@/shared/ui/intelligent-ui";
import type { ChatToolActivity } from "./toolActivity";

export type ChatRole = "user" | "assistant" | "system";

export type ChatMessageStatus = "complete" | "streaming" | "error";

export type ChatPresentation = { id?: string; program: string; canvasItems?: CanvasItemDescriptor[] };

export type ChatMessage = {
  id: string;
  role: ChatRole;
  content: string;
  program?: string;
  activities?: ChatToolActivity[];
  presentationId?: string;
  canvasItems?: ChatPresentation["canvasItems"];
  createdAt: string;
  status: ChatMessageStatus;
};

export type ChatStatus = "idle" | "creating_thread" | "streaming" | "loading_history" | "error";

export type ChatThreadState = {
  threadId: string | null;
  messages: ChatMessage[];
  status: ChatStatus;
  error: string | null;
};

export type ChatStreamEvent =
  | {
      type: "message_delta";
      content: string;
      metadata?: unknown;
    }
  | {
      type: "message_complete";
      content?: string;
      metadata?: unknown;
    }
  | {
      type: "metadata";
      metadata: unknown;
    }
  | {
      type: "error";
      error: string;
    };

export type LangGraphChatInputMessage = {
  role: "user";
  content: string;
};

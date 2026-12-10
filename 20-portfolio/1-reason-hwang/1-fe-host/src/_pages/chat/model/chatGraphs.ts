export const unifiedChatGraphId = "unified_chat_agent";

export const legacyChatGraphIds = [
  "technical_analysis_agent",
  "technical_analysis_canvas_agent",
  "talib_agent",
  "sec_deep_agent",
  "sec_modeling_agent",
];

export const unifiedChatHistoryGraphIds = [unifiedChatGraphId, ...legacyChatGraphIds];

export function supportsChatCanvas(graphId: string): boolean {
  return graphId === unifiedChatGraphId || graphId === "technical_analysis_canvas_agent";
}

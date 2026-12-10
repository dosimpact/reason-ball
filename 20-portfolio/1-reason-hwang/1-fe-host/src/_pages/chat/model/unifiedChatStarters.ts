import type { ConversationStarterGroup } from "@/shared/ui/agent-conversation";
import { secModelingStarterGroups, secResearchStarterGroups } from "./chatStarters";
import { inlineAnalysisStarters, canvasAnalysisStarters } from "./technicalAnalysisStarters";

export const unifiedChatStarterGroups: ConversationStarterGroup[] = [
  {
    title: "가격 · 기술 지표",
    description: "주가와 기술 지표를 확인하고 차트에서 살펴봅니다.",
    starters: [
      inlineAnalysisStarters[0],
      { ...canvasAnalysisStarters[1], displayText: "MSFT 주봉을 Canvas로" },
      { displayText: "TA-Lib RSI 비교", prompt: "AAPL 최근 120개 일봉에서 TA-Lib RSI 7일과 14일을 계산하고 결과를 비교해 줘." },
    ],
  },
  secResearchStarterGroups[0],
  secResearchStarterGroups[1],
  secModelingStarterGroups[0],
  {
    title: "시장 · 공시 함께 보기",
    description: "같은 대화에서 시장 흐름과 기업 공시를 확인합니다.",
    starters: [
      { displayText: "AAPL 추세와 10-K", prompt: "AAPL 최근 120거래일 가격 추세를 분석하고, 저장된 최신 10-K 사업 개요와 위험 요인을 각각 공시 근거와 함께 요약해 줘." },
    ],
  },
];

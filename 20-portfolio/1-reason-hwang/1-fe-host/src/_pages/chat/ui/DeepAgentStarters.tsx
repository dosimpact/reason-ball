import type { ConversationStarterProps } from "@openuidev/react-ui";
import { Activity, ChartNoAxesCombined, ClipboardList, FileSearch, Layers3, Scale } from "lucide-react";
import { unifiedChatStarterGroups } from "../model/unifiedChatStarters";
import "./deep-agent-starters.css";

const [market, filings, business, modeling, combined] = unifiedChatStarterGroups;

export const unifiedChatStarters: ConversationStarterProps[] = [
  { ...market.starters[0], icon: <Activity aria-hidden="true" /> },
  { ...filings.starters[1], icon: <FileSearch aria-hidden="true" /> },
  { ...modeling.starters[0], icon: <Layers3 aria-hidden="true" /> },
  { ...market.starters[1], icon: <ChartNoAxesCombined aria-hidden="true" /> },
  { ...business.starters[2], displayText: "NVDA 위험 요인", icon: <ClipboardList aria-hidden="true" /> },
  { ...combined.starters[0], icon: <Scale aria-hidden="true" /> },
];

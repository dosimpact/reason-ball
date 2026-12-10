import type { ReactNode } from "react";
import { SidebarTrigger } from "@/shared/ui/sidebar";
import { ChatMobileHistory, ChatSidebar, type ChatNavigation } from "./ChatSidebar";
import "./chat-layout.css";
import "./chat-conversation.css";
import "./chat-starters.css";

export function ChatLayout({ title, navigation, headerActions, children }: {
  title: string;
  navigation: ChatNavigation;
  headerActions?: ReactNode;
  children: ReactNode;
}) {
  return <div className="chat-workspace">
    <ChatSidebar {...navigation} />
    <div className="chat-workspace__main">
      <header className="chat-workspace__header">
        <SidebarTrigger className="chat-workspace__host-menu md:hidden" aria-label="메뉴 열기" />
        <ChatMobileHistory {...navigation} />
        <h1>{title}</h1>
        {headerActions}
      </header>
      {children}
    </div>
  </div>;
}

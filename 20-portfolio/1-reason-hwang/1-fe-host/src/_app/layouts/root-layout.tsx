import type { Metadata } from "next";
import type { ReactNode } from "react";

import { localDevToolsEnabled } from "@/shared/config";
import { trackersEnabled } from "../api/trackers-access";
import { AppSidebar, MobileSidebarTrigger } from "@/widgets/host-navigation";
import { HostThemeProvider } from "@/shared/lib/theme";
import { themeInitScript } from "../config/theme-init";
import { HostShell } from "./host-shell";

import "../styles/globals.css";

export const metadata: Metadata = {
  title: "리서치 캔버스",
  description: "질문으로 조사를 시작하고 분석 결과를 캔버스에 정리해 공유하세요.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html suppressHydrationWarning lang="ko">
      <head><script dangerouslySetInnerHTML={{ __html: themeInitScript }} /></head>
      <body suppressHydrationWarning>
        <HostThemeProvider>
          <HostShell navigation={<>
            <AppSidebar
              showDevelopmentTools={localDevToolsEnabled()}
              showTrackers={trackersEnabled()}
            />
            <MobileSidebarTrigger />
          </>}>
            {children}
          </HostShell>
        </HostThemeProvider>
      </body>
    </html>
  );
}

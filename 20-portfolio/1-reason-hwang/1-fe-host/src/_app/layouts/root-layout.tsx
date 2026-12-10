import type { Metadata } from "next";
import { headers } from "next/headers";
import type { ReactNode } from "react";

import { localDevToolsEnabled } from "@/shared/config";
import { AppSidebar, MobileSidebarTrigger } from "@/widgets/host-navigation";
import {
  SidebarInset,
  SidebarProvider,
} from "@/shared/ui/sidebar";

import { HostThemeProvider } from "@/shared/lib/theme";
import { themeInitScript } from "../config/theme-init";

import "../styles/globals.css";

export const metadata: Metadata = {
  title: "리서치 캔버스",
  description: "질문으로 조사를 시작하고 분석 결과를 캔버스에 정리해 공유하세요.",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html suppressHydrationWarning lang="ko" className="font-sans">
      <head><script dangerouslySetInnerHTML={{ __html: themeInitScript }} /></head>
      <body className="font-sans" suppressHydrationWarning>
        <HostThemeProvider>
        <SidebarProvider>
          <AppSidebar showDevelopmentTools={localDevToolsEnabled(await headers())} />
          <MobileSidebarTrigger />
          <SidebarInset className="min-w-0">
            <div className="min-h-svh w-full">
              {children}
            </div>
          </SidebarInset>
        </SidebarProvider>
        </HostThemeProvider>
      </body>
    </html>
  );
}

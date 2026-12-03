import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AppSidebar, MobileSidebarTrigger } from "@/widgets/host-navigation";
import {
  SidebarInset,
  SidebarProvider,
} from "@/shared/ui/sidebar";

import { HostThemeProvider } from "@/shared/lib/theme";
import { themeInitScript } from "../config/theme-init";

import "../styles/globals.css";

export const metadata: Metadata = {
  title: "Reason Hwang Host",
  description: "Next.js module federation host for Reason Hwang remotes.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html suppressHydrationWarning lang="en" className="font-sans">
      <head><script dangerouslySetInnerHTML={{ __html: themeInitScript }} /></head>
      <body className="font-sans" suppressHydrationWarning>
        <HostThemeProvider>
        <SidebarProvider>
          <AppSidebar />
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

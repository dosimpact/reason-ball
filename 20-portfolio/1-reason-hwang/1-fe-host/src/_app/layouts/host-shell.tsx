"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { SidebarInset, SidebarProvider } from "@/shared/ui/sidebar";

export function HostShell({ children, navigation }: { children: ReactNode; navigation: ReactNode }) {
  const pathname = usePathname();
  if (pathname.startsWith("/research-canvas/share/")) return children;

  return <SidebarProvider>
    {navigation}
    <SidebarInset className="min-w-0">
      <div className="min-h-svh w-full">{children}</div>
    </SidebarInset>
  </SidebarProvider>;
}

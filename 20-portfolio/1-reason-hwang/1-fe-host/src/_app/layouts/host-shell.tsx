"use client";

import { usePathname } from "next/navigation";
import { SidebarSlotProvider } from "@/widgets/host-navigation";
import type { ReactNode } from "react";

import { SidebarInset, SidebarProvider } from "@/shared/ui/sidebar";

export function HostShell({ children, navigation }: { children: ReactNode; navigation: ReactNode }) {
  const pathname = usePathname();
  if (pathname.startsWith("/research-canvas/share/")) return children;

  return <SidebarProvider><SidebarSlotProvider>
    {navigation}
    <SidebarInset className="min-w-0">
      <div className="min-h-svh w-full">{children}</div>
    </SidebarInset>
  </SidebarSlotProvider></SidebarProvider>;
}

"use client";

import { canvasHomeRequest } from "@/shared/lib/research-canvas-navigation";
import { Boxes, CheckSquare, ChevronDown, Images, LayoutTemplate, LineChart, MessagesSquare, PanelsTopLeft, Wrench } from "lucide-react";
import Link from "next/link";
import { SidebarOutlet } from "./sidebar-slot";
import { ThemeToggle } from "@/shared/ui/theme-toggle";
import { usePathname } from "next/navigation";
import * as React from "react";

import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
  SidebarTrigger,
  useSidebar,
} from "@/shared/ui/sidebar";

const developmentGroups = [
  {
    title: "Remote Apps",
    items: [
      { title: "Template", href: "/remotes/template", icon: LayoutTemplate },
      { title: "Todo", href: "/remotes/todo", icon: CheckSquare },
    ],
  },
  {
    title: "Operations",
    items: [{ title: "SEC 수집 관리", href: "/sec-collector", icon: Boxes }, { title: "SEC 모델링 관리", href: "/sec-modeling", icon: Boxes }, { title: "DART API Testing", href: "/dart-collector", icon: Boxes }],
  },
  {
    title: "AI Chat",
    items: [{ title: "Deep Agent Chat", href: "/deep-agent-chat", icon: MessagesSquare }],
  },
  {
    title: "Debugging",
    items: [
      { title: "Langgraph dev chat", href: "/langgraph-dev-chat", icon: MessagesSquare },
      { title: "FastAPI 채팅", href: "/fastapi-chat", icon: MessagesSquare },
    ],
  },
  {
    title: "Generative UI",
    items: [
      { title: "OpenUI Lang Catalog", href: "/open-ui/catalog", icon: LayoutTemplate },
      { title: "OpenUI Gallery", href: "/open-ui/gallery", icon: Images },
    ],
  },
];

export function AppSidebar({
  showDevelopmentTools = false,
  showTrackers = false,
  ...props
}: React.ComponentProps<typeof Sidebar> & { showDevelopmentTools?: boolean; showTrackers?: boolean }) {
  const { isMobile, setOpenMobile } = useSidebar();
  const pathname = usePathname();
  const activeHref = developmentGroups.flatMap(group => group.items)
    .filter(item => pathname === item.href || (item.href !== "/" && pathname.startsWith(`${item.href}/`)))
    .sort((first, second) => second.href.length - first.href.length)[0]?.href;

  const [toolsExpanded, setToolsExpanded] = React.useState(Boolean(activeHref));
  const toolsId = React.useId();
  const closeMobileMenu = () => { if (isMobile) setOpenMobile(false); };

  return (
    <Sidebar collapsible="icon" {...props}>
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton
              size="lg"
              tooltip="리서치 캔버스"
              isActive={pathname === "/research-canvas"}
              render={<Link href="/research-canvas" aria-current={pathname === "/research-canvas" ? "page" : undefined}
                onClick={closeMobileMenu}
                onNavigate={event => {
                  if (pathname === "/research-canvas" && !window.dispatchEvent(new Event(canvasHomeRequest, { cancelable: true }))) {
                    event.preventDefault();
                  }
                }} />}
            >
              <div className="flex aspect-square size-8 items-center justify-center rounded-lg bg-sidebar-primary text-sidebar-primary-foreground">
                <PanelsTopLeft className="size-4" aria-hidden="true" />
              </div>
              <span className="truncate text-sm font-semibold">리서치 캔버스</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarContent>
        {showTrackers && (
          <SidebarGroup>
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton
                  tooltip="Macro Trackers"
                  isActive={pathname === "/trackers" || pathname.startsWith("/trackers/")}
                  render={
                    <Link
                      href="/trackers/gold"
                      aria-current={pathname === "/trackers" || pathname.startsWith("/trackers/") ? "page" : undefined}
                      onClick={closeMobileMenu}
                    />
                  }
                >
                  <LineChart aria-hidden="true" />
                  <span>Macro Trackers</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroup>
        )}
        {showDevelopmentTools && <>
          <SidebarGroup>
            <SidebarMenuButton tooltip="개발 도구" aria-expanded={toolsExpanded} aria-controls={toolsId} onClick={() => setToolsExpanded(!toolsExpanded)}>
              <Wrench aria-hidden="true" />
              <span>개발 도구</span>
              <ChevronDown aria-hidden="true" className={`ml-auto transition-transform ${toolsExpanded ? "rotate-180" : ""}`} />
            </SidebarMenuButton>
          </SidebarGroup>
          <div id={toolsId} hidden={!toolsExpanded}>
            {developmentGroups.map(group => <SidebarGroup key={group.title}>
              <SidebarGroupLabel>{group.title}</SidebarGroupLabel>
              <SidebarGroupContent>
                <SidebarMenu>
                  {group.items.map((item) => {
                    const Icon = item.icon;
                    const isActive = activeHref === item.href;

                    return (
                      <SidebarMenuItem key={item.href}>
                        <SidebarMenuButton
                          isActive={isActive}
                          tooltip={item.title}
                          render={<Link href={item.href} aria-current={isActive ? "page" : undefined} onClick={closeMobileMenu} />}
                        >
                          <Icon aria-hidden="true" />
                          <span>{item.title}</span>
                        </SidebarMenuButton>
                      </SidebarMenuItem>
                    );
                  })}
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>)}
          </div>
        </>}
        <SidebarOutlet />
      </SidebarContent>

      <SidebarFooter>
        <div className="flex items-center justify-between gap-2 group-data-[collapsible=icon]:flex-col">
          <SidebarTrigger />
          <ThemeToggle />
        </div>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}

/** Mobile navigation remains reachable without reserving an application header. */
export function MobileSidebarTrigger() {
  const pathname = usePathname();
  if (["/deep-agent-chat", "/langgraph-dev-chat", "/chat", "/fastapi-chat"].includes(pathname)) return null;
  return <SidebarTrigger className="fixed bottom-24 left-4 z-40 size-10 rounded-full border bg-background shadow-md md:hidden" />;
}

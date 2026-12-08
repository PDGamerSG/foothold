import {
  BookOpenIcon, BoxesIcon, ExternalLinkIcon, FileTextIcon, FlaskConicalIcon, GaugeIcon, GitPullRequestArrowIcon,
  MountainIcon, NetworkIcon, TerminalIcon, WrenchIcon,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useLocation } from "wouter";
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarInset,
  SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarRail, SidebarTrigger,
} from "@/components/ui/sidebar";
import { runCypher } from "@/lib/live";
import { Logo } from "./Logo";
import { REPO } from "./NavBar";

type Item = { href: string; label: string; icon: typeof GaugeIcon; external?: boolean };

/** The app's pages, grouped by what a visitor is doing: understanding, watching it run, then fixing. */
export const NAV: { label: string; items: Item[] }[] = [
  {
    label: "Understand",
    items: [
      { href: "/how-it-works", label: "How it works", icon: BookOpenIcon },
      { href: "/", label: "The story", icon: MountainIcon },
    ],
  },
  {
    label: "See it run",
    items: [
      { href: "/dashboard", label: "Live dashboard", icon: GaugeIcon },
      { href: "/try", label: "Try a pull request", icon: GitPullRequestArrowIcon },
      { href: "/explore", label: "Explore routes", icon: NetworkIcon },
      { href: "/queries", label: "Graph queries", icon: TerminalIcon },
    ],
  },
  {
    label: "Fix",
    items: [
      { href: "/plan", label: "Fix plan", icon: WrenchIcon },
    ],
  },
  {
    label: "More",
    items: [
      { href: "/query.html", label: "Cypher console", icon: FlaskConicalIcon, external: true },
      { href: "/report.html", label: "Scan report", icon: FileTextIcon, external: true },
      { href: "/fleet.html", label: "Fleet on Aura", icon: BoxesIcon, external: true },
      { href: REPO, label: "GitHub", icon: ExternalLinkIcon, external: true },
    ],
  },
];

/** Whether the hosted Relate store answers, checked once per page load. */
function useStoreStatus(): "checking" | "live" | "down" {
  const [s, setS] = useState<"checking" | "live" | "down">("checking");
  useEffect(() => {
    const ctl = new AbortController();
    runCypher("RETURN 1 AS ok", {}, { signal: ctl.signal, timeoutMs: 15000 })
      .then(() => setS("live"), () => !ctl.signal.aborted && setS("down"));
    return () => ctl.abort();
  }, []);
  return s;
}

function StoreStatus() {
  const s = useStoreStatus();
  const tone = s === "live" ? "bg-lichen" : s === "down" ? "bg-chalk" : "bg-ink-3 animate-pulse";
  const text = s === "live" ? "Relate store live" : s === "down" ? "Store offline: showing the committed scan" : "Checking the store…";
  return (
    <p className="label flex items-center gap-2 px-2 text-ink-3 group-data-[collapsible=icon]:hidden" role="status">
      <span aria-hidden className={`size-1.5 shrink-0 rounded-full ${tone}`} />
      {text}
    </p>
  );
}

/**
 * The app's frame: navigation in a collapsible sidebar on the left (a sheet on phones), the page on the right.
 * ⌘B or Ctrl+B collapses it to icons.
 */
export function AppShell({ title, children, actions }: { title: string; children: ReactNode; actions?: ReactNode }) {
  const [loc] = useLocation();
  return (
    <SidebarProvider className="min-h-full">
      <Sidebar collapsible="icon" variant="sidebar">
        <SidebarHeader className="h-14 justify-center px-3">
          <div className="group-data-[collapsible=icon]:hidden"><Logo /></div>
        </SidebarHeader>
        <SidebarContent>
          {NAV.map((g) => (
            <SidebarGroup key={g.label}>
              <SidebarGroupLabel>{g.label}</SidebarGroupLabel>
              <SidebarGroupContent>
                <SidebarMenu>
                  {g.items.map((it) => {
                    const active = !it.external && loc === it.href;
                    const Icon = it.icon;
                    return (
                      <SidebarMenuItem key={it.href}>
                        <SidebarMenuButton
                          isActive={active} tooltip={it.label}
                          render={it.external ? <a href={it.href} /> : <Link href={it.href} aria-current={active ? "page" : undefined} />}
                        >
                          <Icon />
                          <span>{it.label}</span>
                        </SidebarMenuButton>
                      </SidebarMenuItem>
                    );
                  })}
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>
          ))}
        </SidebarContent>
        <SidebarFooter className="pb-4">
          <StoreStatus />
        </SidebarFooter>
        <SidebarRail />
      </Sidebar>
      <SidebarInset className="min-w-0 bg-canvas">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-canvas/90 px-4 backdrop-blur md:px-6">
          <SidebarTrigger className="-ml-1" />
          <span aria-hidden className="h-4 w-px bg-line-strong" />
          <p className="min-w-0 flex-1 truncate text-heading-s text-snow">{title}</p>
          {actions}
        </header>
        {/* Block flow, so a page's mx-auto container takes the inset's width instead of its content's. */}
        <div className="w-full min-w-0">{children}</div>
      </SidebarInset>
    </SidebarProvider>
  );
}

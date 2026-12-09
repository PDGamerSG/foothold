import {
  BookOpenIcon, BotIcon, BoxesIcon, ClipboardListIcon, CompassIcon, ExternalLinkIcon, FileTextIcon, FlaskConicalIcon, FolderGit2Icon,
  GaugeIcon, GitPullRequestArrowIcon, HistoryIcon, HouseIcon, ListOrderedIcon, MoonIcon, NetworkIcon, ScaleIcon, SunIcon, TerminalIcon, WrenchIcon,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useLocation } from "wouter";
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarInset,
  SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarRail, SidebarTrigger,
} from "@/components/ui/sidebar";
import { runCypher } from "@/lib/live";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Logo } from "./Logo";
import { REPO } from "./NavBar";
import { TourReturn } from "./TourReturn";
import { WorkspaceCard } from "./WorkspaceSwitch";

type Item = { href: string; label: string; icon: typeof GaugeIcon; external?: boolean };

/** The app's pages in the order a first-time reader needs them. Everything opens inside the app, with this sidebar. */
export const NAV: { label: string; items: Item[] }[] = [
  {
    label: "Start",
    items: [
      { href: "/", label: "Home", icon: HouseIcon },
      { href: "/tour", label: "Start here", icon: CompassIcon },
      { href: "/dashboard", label: "Live dashboard", icon: GaugeIcon },
      { href: "/briefing", label: "Briefing", icon: ClipboardListIcon },
    ],
  },
  {
    label: "Investigate",
    items: [
      { href: "/explore", label: "Explore routes", icon: NetworkIcon },
      { href: "/try", label: "Try a pull request", icon: GitPullRequestArrowIcon },
      { href: "/queue", label: "Risk queue", icon: ListOrderedIcon },
      { href: "/plan", label: "Fix plan", icon: WrenchIcon },
      { href: "/history", label: "History", icon: HistoryIcon },
    ],
  },
  {
    label: "Your code",
    items: [
      { href: "/repos", label: "Repositories", icon: FolderGit2Icon },
      { href: "/agents", label: "Connect an agent", icon: BotIcon },
    ],
  },
  {
    label: "Query",
    items: [
      { href: "/console", label: "Cypher console", icon: TerminalIcon },
      { href: "/queries", label: "Named queries", icon: FlaskConicalIcon },
    ],
  },
  {
    label: "Learn",
    items: [
      { href: "/how-it-works", label: "How it works", icon: BookOpenIcon },
      { href: "/evaluation", label: "Evaluation", icon: ScaleIcon },
      { href: "/report", label: "Scan report", icon: FileTextIcon },
      { href: "/fleet", label: "Fleet on Aura", icon: BoxesIcon },
      { href: REPO, label: "GitHub", icon: ExternalLinkIcon, external: true },
    ],
  },
];

/** Whether the hosted Relate store answers, checked once per page load. */
type StoreState = "checking" | "live" | "down";
let storeCheck: Promise<StoreState> | null = null;
let storeKnown: StoreState = "checking";

/**
 * The check runs once per page load and every page's sidebar shares it: each page mounts its own AppShell, and a
 * fresh check per page would flash "Checking the store…" and send a query on every click.
 */
function useStoreStatus(): StoreState {
  const [s, setS] = useState<StoreState>(storeKnown);
  useEffect(() => {
    let live = true;
    storeCheck ??= runCypher("RETURN 1 AS ok", {}, { timeoutMs: 15000 }).then(
      () => (storeKnown = "live"),
      () => (storeKnown = "down"),
    );
    storeCheck.then((v) => live && setS(v));
    return () => { live = false; };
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

/** Switches between the light (default) and dark themes; remembered across visits. */
function ThemeToggle() {
  const [theme, setTheme] = useTheme();
  const next = theme === "dark" ? "light" : "dark";
  const label = next === "dark" ? "Dark theme" : "Light theme";
  const Icon = next === "dark" ? MoonIcon : SunIcon;
  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <SidebarMenuButton tooltip={label} onClick={() => setTheme(next)} aria-label={`Switch to the ${next} theme`}>
          <Icon />
          <span>{label}</span>
        </SidebarMenuButton>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}

/**
 * The app's frame: navigation in a collapsible sidebar on the left (a sheet on phones), the page on the right.
 * ⌘B or Ctrl+B collapses it to icons.
 */
export function AppShell({ title, children, actions, bare = false, defaultOpen = true }: {
  title: string; children: ReactNode; actions?: ReactNode;
  /** Full-height page that draws its own header (the explorer): no app header, no scrolling wrapper. */
  bare?: boolean; defaultOpen?: boolean;
}) {
  const [loc] = useLocation();
  return (
    <SidebarProvider className="min-h-full" defaultOpen={defaultOpen}>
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
                    const active = !it.external && (loc === it.href || (it.href !== "/" && loc.startsWith(`${it.href}/`)));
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
        <SidebarFooter className="gap-3 pb-4">
          <WorkspaceCard />
          <ThemeToggle />
          <StoreStatus />
        </SidebarFooter>
        <SidebarRail />
      </Sidebar>
      <SidebarInset className={cn("min-w-0 bg-canvas", bare && "h-svh overflow-hidden")}>
        {bare ? children : (<>
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-canvas/90 px-4 backdrop-blur md:px-6">
          <SidebarTrigger className="-ml-1" />
          <span aria-hidden className="h-4 w-px bg-line-strong" />
          <p className="min-w-0 flex-1 truncate text-heading-s text-snow">{title}</p>
          {actions}
        </header>
        {/* Block flow, so a page's mx-auto container takes the inset's width instead of its content's. */}
        <div className="w-full min-w-0">{children}</div>
        </>)}
        <TourReturn />
      </SidebarInset>
    </SidebarProvider>
  );
}

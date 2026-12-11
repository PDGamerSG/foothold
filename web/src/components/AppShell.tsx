import {
  ActivityIcon, BookOpenIcon, BotIcon, BoxesIcon, ClipboardListIcon, CompassIcon, ExternalLinkIcon, FileTextIcon, FlaskConicalIcon, FolderGit2Icon,
  GaugeIcon, GitPullRequestArrowIcon, HistoryIcon, ListOrderedIcon, MapIcon, MessagesSquareIcon, MoonIcon, NetworkIcon, PlayCircleIcon, PlusIcon, ScaleIcon, SunIcon, TerminalIcon, WrenchIcon,
} from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useSearch } from "wouter";
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarInset,
  SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarMenuSub, SidebarMenuSubButton, SidebarMenuSubItem, SidebarProvider, SidebarRail,
  SidebarTrigger, useSidebar,
} from "@/components/ui/sidebar";
import { runCypher } from "@/lib/live";
import { scanHref, useMyRepos } from "@/lib/myRepos";
import { useTheme } from "@/lib/theme";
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
      { href: "/demo", label: "Watch the demo", icon: PlayCircleIcon },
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
      { href: "/pulse", label: "Pulse", icon: ActivityIcon },
      { href: "/plan", label: "Fix plan", icon: WrenchIcon },
      { href: "/history", label: "History", icon: HistoryIcon },
      { href: "/meetings", label: "Meetings", icon: MessagesSquareIcon },
    ],
  },
  {
    label: "Your code",
    items: [
      { href: "/repos/add", label: "Add your repository", icon: PlusIcon },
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
      { href: "/roadmap", label: "Roadmap", icon: MapIcon },
      { href: "/report", label: "Scan report", icon: FileTextIcon },
      { href: "/fleet", label: "Fleet on Aura", icon: BoxesIcon },
      { href: REPO, label: "GitHub", icon: ExternalLinkIcon, external: true },
    ],
  },
];

/** The reader's own repositories, under "Add your repository": each opens its saved scan. */
function MyRepoItems() {
  const mine = useMyRepos();
  const [loc] = useLocation();
  const search = useSearch();
  const current = loc === "/repos/scan" ? new URLSearchParams(search).get("repo")?.toLowerCase() : undefined;
  if (mine.length === 0) return null;
  return (
    <SidebarMenuItem>
      <SidebarMenuSub>
        {mine.map((m) => {
          const active = current === m.repo.toLowerCase();
          return (
            <SidebarMenuSubItem key={m.repo}>
              <SidebarMenuSubButton isActive={active} title={m.repo} render={<Link href={scanHref(m.repo)} aria-current={active ? "page" : undefined} />}>
                <span className="truncate">{m.repo.split("/")[1]}</span>
                {m.summary.high + m.summary.from_anyone > 0 && (
                  <span aria-label={`${m.summary.high} high`} className="ml-auto size-1.5 shrink-0 rounded-full bg-rope" />
                )}
              </SidebarMenuSubButton>
            </SidebarMenuSubItem>
          );
        })}
      </SidebarMenuSub>
    </SidebarMenuItem>
  );
}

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

const OPEN_KEY = "foothold.sidebar";
function savedOpen(): boolean {
  try { return localStorage.getItem(OPEN_KEY) !== "closed"; } catch { return true; }
}

/** Lets a page ask for the sidebar folded while it is open (the 3D explorer), without changing the reader's choice. */
const FrameContext = createContext<{ fold: (v: boolean | null) => void } | null>(null);

/** The sidebar's navigation. Mounted once, so its scroll position and the reader's place in it survive every click. */
function Nav() {
  const [loc] = useLocation();
  const { isMobile, openMobile, setOpenMobile } = useSidebar();
  const content = useRef<HTMLDivElement>(null);
  // A new page closes the phone menu.
  useEffect(() => { if (isMobile) setOpenMobile(false); }, [loc, isMobile, setOpenMobile]);
  // The current page's link is brought into view if it is not: a page opened directly or from a link elsewhere, or the
  // phone menu opened again. A link already in view is left where the reader put it.
  useEffect(() => {
    // Next frame: the phone menu's sheet mounts its content after it opens.
    const id = requestAnimationFrame(() => {
      const box = content.current;
      const active = box?.querySelector<HTMLElement>('[aria-current="page"]');
      if (!box || !active) return;
      const a = active.getBoundingClientRect(), b = box.getBoundingClientRect();
      if (a.top < b.top || a.bottom > b.bottom) active.scrollIntoView({ block: "nearest" });
    });
    return () => cancelAnimationFrame(id);
  }, [loc, openMobile]);
  return (
    <Sidebar collapsible="icon" variant="sidebar">
      <SidebarHeader className="h-14 justify-center px-3">
        <div className="group-data-[collapsible=icon]:hidden"><Logo /></div>
      </SidebarHeader>
      <SidebarContent ref={content}>
        {NAV.map((g) => (
          <SidebarGroup key={g.label}>
            <SidebarGroupLabel>{g.label}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {g.items.map((it) => {
                  const active = !it.external && (loc === it.href || (it.href !== "/" && it.href !== "/repos" && loc.startsWith(`${it.href}/`))
                    || (it.href === "/repos" && /^\/repos\/(?!add$|scan$)/.test(loc)));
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
                {g.label === "Your code" && <MyRepoItems />}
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
  );
}

/**
 * The app's frame, rendered once around every route except the landing page: navigation in a collapsible sidebar
 * on the left (a sheet on phones), the page on the right. Because it does not remount when the page changes, the
 * sidebar keeps its scroll position, its folded or open state, and nothing in it flashes. ⌘B or Ctrl+B folds it.
 */
export function AppFrame({ children }: { children: ReactNode }) {
  const [loc] = useLocation();
  const [open, setOpenState] = useState(savedOpen);
  const [folded, setFolded] = useState<boolean | null>(null);
  const onOpenChange = useCallback((v: boolean) => {
    if (folded !== null) { setFolded(!v); return; } // a choice made on a page that folds it lasts for that page
    setOpenState(v);
    try { localStorage.setItem(OPEN_KEY, v ? "open" : "closed"); } catch { /* storage blocked */ }
  }, [folded]);
  const ctx = useMemo(() => ({ fold: setFolded }), []);
  // The landing page is full-bleed with its own bar; the sidebar's logo leads back to it.
  if (loc === "/") return <>{children}</>;
  return (
    <FrameContext.Provider value={ctx}>
      <SidebarProvider className="min-h-full" open={folded === null ? open : !folded} onOpenChange={onOpenChange}>
        <Nav />
        <SidebarInset className="min-w-0 bg-canvas">
          {children}
          <TourReturn />
        </SidebarInset>
      </SidebarProvider>
    </FrameContext.Provider>
  );
}

/**
 * One page inside the frame: its header with the sidebar button and title, then the page. `bare` pages (the
 * explorer, framed reports) fill the screen and draw their own header.
 */
export function AppShell({ title, children, actions, bare = false, defaultOpen = true }: {
  title: string; children: ReactNode; actions?: ReactNode;
  /** Full-height page that draws its own header (the explorer): no app header, no scrolling wrapper. */
  bare?: boolean;
  /** false: fold the sidebar while this page is open, and give the reader's choice back when they leave. */
  defaultOpen?: boolean;
}) {
  const frame = useContext(FrameContext);
  useEffect(() => {
    if (defaultOpen || !frame) return;
    frame.fold(true);
    return () => frame.fold(null);
  }, [defaultOpen, frame]);
  if (bare) return <div className="h-svh min-w-0 overflow-hidden">{children}</div>;
  return (
    <>
      <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-canvas/90 px-4 backdrop-blur md:px-6">
        <SidebarTrigger className="-ml-1" />
        <span aria-hidden className="h-4 w-px bg-line-strong" />
        <p className="min-w-0 flex-1 truncate text-heading-s text-snow">{title}</p>
        {actions}
      </header>
      {/* Block flow, so a page's mx-auto container takes the inset's width instead of its content's. */}
      <div className="w-full min-w-0">{children}</div>
    </>
  );
}

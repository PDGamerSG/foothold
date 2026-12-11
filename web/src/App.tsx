import { Suspense, useEffect } from "react";
import { Redirect, Route, Switch, useLocation } from "wouter";
import { AppErrorBoundary } from "@/components/AppErrorBoundary";
import { AppFrame } from "@/components/AppShell";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { DataProvider } from "@/lib/DataProvider";
import { lazyPage, preloadWhenIdle } from "@/lib/lazyPage";
import { loadMassif } from "@/scene/massif";
import NotFound from "@/pages/NotFound";

const Landing = lazyPage(() => import("@/pages/landing/LandingPage"));
const Explore = lazyPage(() => import("@/pages/explore/ExplorePage"));
const PlanPage = lazyPage(() => import("@/pages/PlanPage"));
const QueriesPage = lazyPage(() => import("@/pages/QueriesPage"));
const HowItWorks = lazyPage(() => import("@/pages/how/HowItWorksPage"));
const Dashboard = lazyPage(() => import("@/pages/dashboard/DashboardPage"));
const TryPage = lazyPage(() => import("@/pages/try/TryPage"));
const ConsolePage = lazyPage(() => import("@/pages/ConsolePage"));
const ReposPage = lazyPage(() => import("@/pages/repos/ReposPage"));
const RepoPage = lazyPage(() => import("@/pages/repos/ReposPage").then((m) => ({ default: m.RepoPage })));
const AddRepoPage = lazyPage(() => import("@/pages/repos/ReposPage").then((m) => ({ default: m.AddRepoPage })));
const RepoScanPage = lazyPage(() => import("@/pages/repos/ReposPage").then((m) => ({ default: m.RepoScanPage })));
const ReportPage = lazyPage(() => import("@/pages/FramedPage").then((m) => ({ default: m.ReportPage })));
const FleetPage = lazyPage(() => import("@/pages/FramedPage").then((m) => ({ default: m.FleetPage })));
const TourPage = lazyPage(() => import("@/pages/tour/TourPage"));
const BriefingPage = lazyPage(() => import("@/pages/briefing/BriefingPage"));
const QueuePage = lazyPage(() => import("@/pages/queue/QueuePage"));
const AgentsPage = lazyPage(() => import("@/pages/agents/AgentsPage"));
const NodePage = lazyPage(() => import("@/pages/node/NodePage"));
const EvaluationPage = lazyPage(() => import("@/pages/evaluation/EvaluationPage"));
const HistoryPage = lazyPage(() => import("@/pages/history/HistoryPage"));
const DemoPage = lazyPage(() => import("@/pages/demo/DemoPage"));
const RoadmapPage = lazyPage(() => import("@/pages/roadmap/RoadmapPage"));
const PulsePage = lazyPage(() => import("@/pages/pulse/PulsePage"));
const MeetingsPage = lazyPage(() => import("@/pages/meetings/MeetingsPage"));

const PAGES = [
  Landing, Explore, PlanPage, QueriesPage, HowItWorks, Dashboard, TryPage, ConsolePage, ReposPage, RepoPage, AddRepoPage, RepoScanPage,
  ReportPage, FleetPage, TourPage, BriefingPage, QueuePage, AgentsPage, NodePage, EvaluationPage, HistoryPage, DemoPage, RoadmapPage,
  PulsePage, MeetingsPage,
];

/** Once the first page is on screen, fetch every other page's code while the browser is idle. */
function PreloadPages() {
  useEffect(() => preloadWhenIdle(PAGES), []);
  return null;
}

/**
 * Where the reader was on each page, so Back and Forward return there instead of to the top. A new page opened by a
 * link starts at its top, as a full page load would; a #hash still scrolls to its target.
 */
const scrollAt = new Map<string, number>();
let fromHistory = false;
if (typeof window !== "undefined") {
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  window.addEventListener("popstate", () => { fromHistory = true; });
}

function ScrollReset() {
  const [loc] = useLocation();
  useEffect(() => {
    const save = () => scrollAt.set(loc, window.scrollY);
    if (window.location.hash) {
      fromHistory = false;
    } else if (fromHistory) {
      fromHistory = false;
      // The page may still be laying out (live panels, lazy parts): try for a moment until it is tall enough.
      const y = scrollAt.get(loc) ?? 0;
      const until = performance.now() + 1500;
      const step = () => {
        window.scrollTo(0, y);
        if (Math.abs(window.scrollY - y) > 2 && performance.now() < until) requestAnimationFrame(step);
      };
      step();
    } else {
      window.scrollTo(0, 0);
    }
    window.addEventListener("scroll", save, { passive: true });
    return () => window.removeEventListener("scroll", save);
  }, [loc]);
  return null;
}

/** A page that throws shows the error inside the frame; opening another page from the sidebar recovers. */
function PageBoundary({ children }: { children: React.ReactNode }) {
  const [loc] = useLocation();
  return <AppErrorBoundary key={loc}>{children}</AppErrorBoundary>;
}

export default function App() {
  return (
    <TooltipProvider delay={300}>
    <DataProvider loadMassif={loadMassif}>
      <AppErrorBoundary>
      <ScrollReset />
      <PreloadPages />
      <AppFrame>
      <PageBoundary>
      {/* The frame keeps the sidebar on screen while a page's code downloads; only the page area waits. */}
      <Suspense fallback={null}>
        <Switch>
          <Route path="/" component={Landing} />
          <Route path="/story"><Redirect to="/" replace /></Route>
          <Route path="/how-it-works" component={HowItWorks} />
          <Route path="/dashboard" component={Dashboard} />
          <Route path="/console" component={ConsolePage} />
          <Route path="/repos" component={ReposPage} />
          <Route path="/repos/add" component={AddRepoPage} />
          <Route path="/repos/scan" component={RepoScanPage} />
          <Route path="/repos/:name" component={RepoPage} />
          <Route path="/report" component={ReportPage} />
          <Route path="/fleet" component={FleetPage} />
          <Route path="/try" component={TryPage} />
          <Route path="/explore" component={Explore} />
          <Route path="/plan" component={PlanPage} />
          <Route path="/queries" component={QueriesPage} />
          <Route path="/tour" component={TourPage} />
          <Route path="/briefing" component={BriefingPage} />
          <Route path="/queue" component={QueuePage} />
          <Route path="/agents" component={AgentsPage} />
          <Route path="/node" component={NodePage} />
          <Route path="/node/:key" component={NodePage} />
          <Route path="/evaluation" component={EvaluationPage} />
          <Route path="/history" component={HistoryPage} />
          <Route path="/pulse" component={PulsePage} />
          <Route path="/meetings" component={MeetingsPage} />
          <Route path="/demo" component={DemoPage} />
          <Route path="/roadmap" component={RoadmapPage} />
          <Route component={NotFound} />
        </Switch>
      </Suspense>
      </PageBoundary>
      </AppFrame>
      </AppErrorBoundary>
      <Toaster position="bottom-center" />
    </DataProvider>
    </TooltipProvider>
  );
}

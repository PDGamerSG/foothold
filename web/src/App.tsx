import { Suspense, useEffect } from "react";
import { Redirect, Route, Switch, useLocation } from "wouter";
import { AppErrorBoundary } from "@/components/AppErrorBoundary";
import { AppShell } from "@/components/AppShell";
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

const PAGES = [
  Landing, Explore, PlanPage, QueriesPage, HowItWorks, Dashboard, TryPage, ConsolePage, ReposPage, RepoPage, RepoScanPage,
  ReportPage, FleetPage, TourPage, BriefingPage, QueuePage, AgentsPage, NodePage, EvaluationPage, HistoryPage,
];

/** Once the first page is on screen, fetch every other page's code while the browser is idle. */
function PreloadPages() {
  useEffect(() => preloadWhenIdle(PAGES), []);
  return null;
}

/**
 * Shown only if a page's code is still downloading when it is opened. App pages keep the sidebar and an empty
 * canvas instead of a blank screen; the landing draws nothing until it is in, as before.
 */
function PageFallback() {
  const [loc] = useLocation();
  if (loc === "/") return null;
  return <AppShell title="" defaultOpen={!loc.startsWith("/explore")}>{null}</AppShell>;
}

/** A new page starts at its top, as a full page load would (a #hash still scrolls to its target). */
function ScrollReset() {
  const [loc] = useLocation();
  useEffect(() => {
    if (!window.location.hash) window.scrollTo(0, 0);
  }, [loc]);
  return null;
}

export default function App() {
  return (
    <TooltipProvider delay={300}>
    <DataProvider loadMassif={loadMassif}>
      <AppErrorBoundary>
      <Suspense fallback={<PageFallback />}>
        <ScrollReset />
        <PreloadPages />
        <Switch>
          <Route path="/" component={Landing} />
          <Route path="/story"><Redirect to="/" replace /></Route>
          <Route path="/how-it-works" component={HowItWorks} />
          <Route path="/dashboard" component={Dashboard} />
          <Route path="/console" component={ConsolePage} />
          <Route path="/repos" component={ReposPage} />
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
          <Route component={NotFound} />
        </Switch>
      </Suspense>
      </AppErrorBoundary>
      <Toaster position="bottom-center" />
    </DataProvider>
    </TooltipProvider>
  );
}

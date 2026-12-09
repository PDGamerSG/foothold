import { lazy, Suspense, useEffect } from "react";
import { Redirect, Route, Switch, useLocation } from "wouter";
import { AppErrorBoundary } from "@/components/AppErrorBoundary";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { DataProvider } from "@/lib/DataProvider";
import { loadMassif } from "@/scene/massif";
import NotFound from "@/pages/NotFound";

const Landing = lazy(() => import("@/pages/landing/LandingPage"));
const Explore = lazy(() => import("@/pages/explore/ExplorePage"));
const PlanPage = lazy(() => import("@/pages/PlanPage"));
const QueriesPage = lazy(() => import("@/pages/QueriesPage"));
const HowItWorks = lazy(() => import("@/pages/how/HowItWorksPage"));
const Dashboard = lazy(() => import("@/pages/dashboard/DashboardPage"));
const TryPage = lazy(() => import("@/pages/try/TryPage"));
const ConsolePage = lazy(() => import("@/pages/ConsolePage"));
const ReposPage = lazy(() => import("@/pages/repos/ReposPage"));
const RepoPage = lazy(() => import("@/pages/repos/ReposPage").then((m) => ({ default: m.RepoPage })));
const RepoScanPage = lazy(() => import("@/pages/repos/ReposPage").then((m) => ({ default: m.RepoScanPage })));
const ReportPage = lazy(() => import("@/pages/FramedPage").then((m) => ({ default: m.ReportPage })));
const FleetPage = lazy(() => import("@/pages/FramedPage").then((m) => ({ default: m.FleetPage })));
const TourPage = lazy(() => import("@/pages/tour/TourPage"));
const BriefingPage = lazy(() => import("@/pages/briefing/BriefingPage"));
const QueuePage = lazy(() => import("@/pages/queue/QueuePage"));
const AgentsPage = lazy(() => import("@/pages/agents/AgentsPage"));
const NodePage = lazy(() => import("@/pages/node/NodePage"));
const EvaluationPage = lazy(() => import("@/pages/evaluation/EvaluationPage"));
const HistoryPage = lazy(() => import("@/pages/history/HistoryPage"));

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
      <Suspense fallback={null}>
        <ScrollReset />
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

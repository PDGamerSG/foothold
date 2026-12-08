import { ExternalLinkIcon } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { buttonVariants } from "@/components/ui/button";
import { SidebarTrigger } from "@/components/ui/sidebar";

/**
 * A single-file page built next to the app (the scan report from `foothold view`, the fleet page from Aura), shown
 * inside the app so the sidebar stays. The page itself is served from the same origin.
 */
export function FramedPage({ title, src, note }: { title: string; src: string; note: string }) {
  return (
    <AppShell title={title} bare>
      <div className="flex h-full flex-col">
        <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line px-4 md:px-6">
          <FramedTrigger />
          <p className="min-w-0 flex-1 truncate text-heading-s text-snow">{title}</p>
          <span className="hidden text-body-s text-ink-3 lg:inline">{note}</span>
          <a href={src} target="_blank" rel="noopener" className={buttonVariants({ variant: "ghost", size: "sm" })}>
            Open on its own<ExternalLinkIcon data-icon="inline-end" />
          </a>
        </header>
        <iframe src={src} title={title} className="min-h-0 w-full flex-1 border-0 bg-canvas" />
      </div>
    </AppShell>
  );
}

function FramedTrigger() {
  return <><SidebarTrigger className="-ml-1" /><span aria-hidden className="h-4 w-px bg-line-strong" /></>;
}

export const ReportPage = () => (
  <FramedPage title="Scan report" src="/report.html" note="foothold view stores/acme.rl: one HTML file, no server" />
);
export const FleetPage = () => (
  <FramedPage title="Fleet on Aura" src="/fleet.html" note="Aggregate scan summaries published to Neo4j Aura" />
);

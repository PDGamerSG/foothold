import { Link } from "wouter";
import type { Database } from "@/lib/live";
import { WORKSPACES, useWorkspace } from "@/lib/workspace";
import { cn } from "@/lib/utils";
import { WorkspaceSwitch } from "./WorkspaceSwitch";

/**
 * A strip at the top of a page saying, in one line, what the page shows and which graph it reads. A page that reads
 * either store (`supports` has both) gets the switch; a page that reads one store says so, and says where the other
 * one lives, so a reader never mistakes the made-up Acme company for their own code.
 */
export function DataNote({ what, supports = ["acme"], className }: { what: string; supports?: Database[]; className?: string }) {
  const [db] = useWorkspace();
  const both = supports.length > 1;
  const shown: Database = both ? db : supports[0];
  const w = WORKSPACES[shown];
  return (
    <div className={cn("flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-line bg-raised px-4 py-3", className)} role="note">
      <p className="min-w-0 flex-1 basis-80 text-body-s text-ink-2">
        <span className={cn("mr-2 inline-flex items-center gap-1.5 rounded-sm px-1.5 py-0.5 text-label font-semibold", w.real ? "bg-lichen-tint text-lichen" : "bg-rope-tint text-rope")}>
          {w.real ? "Real data" : "Example data"}
        </span>
        {what}
        {!both && shown === "acme" && db === "repos" && (
          <> Your repositories are on <Link href="/repos" className="text-snow underline underline-offset-4">Repositories</Link>.</>
        )}
      </p>
      {both ? <WorkspaceSwitch size="sm" /> : <span className="label text-ink-3">Reads: {w.label}</span>}
    </div>
  );
}

import type { Database } from "@/lib/live";
import { WORKSPACES, useWorkspace } from "@/lib/workspace";
import { cn } from "@/lib/utils";

/** Two buttons, one per graph. `only` limits the choice for a page that can read one store. */
export function WorkspaceSwitch({ className, size = "md" }: { className?: string; size?: "sm" | "md" }) {
  const [db, setDb] = useWorkspace();
  return (
    <div role="radiogroup" aria-label="Graph to read" className={cn("inline-grid grid-cols-2 gap-0.5 rounded-md border border-line bg-canvas p-0.5", className)}>
      {(Object.keys(WORKSPACES) as Database[]).map((k) => (
        <button
          key={k} type="button" role="radio" aria-checked={db === k} onClick={() => setDb(k)}
          className={cn(
            "rounded-[5px] px-2.5 font-medium whitespace-nowrap transition-colors",
            size === "sm" ? "py-1 text-label" : "py-1.5 text-body-s",
            db === k ? "bg-rope-fill text-on-rope" : "text-ink-2 hover:bg-lift hover:text-snow",
          )}
        >
          {size === "sm" ? WORKSPACES[k].short : WORKSPACES[k].label}
        </button>
      ))}
    </div>
  );
}

/** The sidebar card: which graph the pages read, and a switch. Hidden when the sidebar is folded to icons. */
export function WorkspaceCard() {
  const [db] = useWorkspace();
  const w = WORKSPACES[db];
  return (
    <div className="mx-1 space-y-2 rounded-md border border-line bg-raised p-2.5 group-data-[collapsible=icon]:hidden">
      <p className="label text-ink-3">Graph you are reading</p>
      <WorkspaceSwitch size="sm" className="w-full" />
      <p className="text-label text-ink-3" title={w.blurb}>{w.line}</p>
    </div>
  );
}

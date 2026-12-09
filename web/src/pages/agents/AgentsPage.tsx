import { AppShell } from "@/components/AppShell";
import { DataNote } from "@/components/DataNote";

/** Placeholder while the page is built. */
export default function AgentsPage() {
  return (
    <AppShell title="Connect an agent">
      <div className="mx-auto max-w-6xl space-y-6 px-6 py-12 md:px-10">
        <h1 className="font-display text-display-m text-snow">Connect an agent</h1>
        <DataNote what="Plug Foothold into a coding agent: a pre-edit check and the graph over MCP." />
      </div>
    </AppShell>
  );
}

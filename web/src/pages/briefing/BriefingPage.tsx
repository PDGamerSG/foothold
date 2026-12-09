import { AppShell } from "@/components/AppShell";
import { DataNote } from "@/components/DataNote";

/** Placeholder while the page is built. */
export default function BriefingPage() {
  return (
    <AppShell title="Briefing">
      <div className="mx-auto max-w-6xl space-y-6 px-6 py-12 md:px-10">
        <h1 className="font-display text-display-m text-snow">Briefing</h1>
        <DataNote what="A one-page security briefing for the graph you are reading." />
      </div>
    </AppShell>
  );
}

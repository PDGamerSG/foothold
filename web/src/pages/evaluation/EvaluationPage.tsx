import { AppShell } from "@/components/AppShell";
import { DataNote } from "@/components/DataNote";

/** Placeholder while the page is built. */
export default function EvaluationPage() {
  return (
    <AppShell title="Evaluation">
      <div className="mx-auto max-w-6xl space-y-6 px-6 py-12 md:px-10">
        <h1 className="font-display text-display-m text-snow">Evaluation</h1>
        <DataNote what="How well Foothold's answers hold up, measured." />
      </div>
    </AppShell>
  );
}

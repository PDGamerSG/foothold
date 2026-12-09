import { AppShell } from "@/components/AppShell";
import { DataNote } from "@/components/DataNote";

/** Placeholder while the page is built. */
export default function QueuePage() {
  return (
    <AppShell title="Risk queue">
      <div className="mx-auto max-w-6xl space-y-6 px-6 py-12 md:px-10">
        <h1 className="font-display text-display-m text-snow">Risk queue</h1>
        <DataNote what="Every open route and repository warning, ranked, with filters." />
      </div>
    </AppShell>
  );
}

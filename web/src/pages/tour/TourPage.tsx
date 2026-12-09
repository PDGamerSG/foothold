import { AppShell } from "@/components/AppShell";
import { DataNote } from "@/components/DataNote";

/** Placeholder while the page is built. */
export default function TourPage() {
  return (
    <AppShell title="Start here">
      <div className="mx-auto max-w-6xl space-y-6 px-6 py-12 md:px-10">
        <h1 className="font-display text-display-m text-snow">Start here</h1>
        <DataNote what="A guided walk through Foothold in six short steps." />
      </div>
    </AppShell>
  );
}

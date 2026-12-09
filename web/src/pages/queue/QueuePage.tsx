import { AppShell } from "@/components/AppShell";
import { DataNote } from "@/components/DataNote";
import { Kicker } from "@/components/Kicker";
import { useWorkspace } from "@/lib/workspace";
import { Footer } from "@/pages/landing/sections/Footer";
import { AcmeQueue } from "./AcmeQueue";
import { ReposQueue } from "./ReposQueue";

/** Every open route (and, for the account's repositories, every warning) in one ranked list, like a triage inbox. */
export default function QueuePage() {
  const [db] = useWorkspace();
  return (
    <AppShell title="Risk queue">
      <div className="mx-auto max-w-6xl space-y-8 px-6 py-12 md:px-10">
        <header className="max-w-4xl space-y-4">
          <Kicker label="Risk queue" />
          <h1 className="font-display text-display-m text-snow">What to fix first</h1>
          <p className="text-body-l text-ink-2">
            The risk queue lists every open route in one place, worst first. A route is a chain of access from a foothold
            (someone who can get in, such as any GitHub user) to a crown jewel (production data, or what a CI job holds);
            each link in the chain is a hop. Proven routes come first, then shorter ones, then crown jewels that more routes
            reach. Work down from the top: open a route to see each hop, apply its fix, and download the list you filtered as
            a brief for whoever owns the fix.
          </p>
        </header>
        <DataNote
          supports={["acme", "repos"]}
          what={db === "acme"
            ? "Every route in the Acme graph, ranked, with the tested fix that closes it."
            : "Every route in the account's repositories, ranked, and every warning their workflow files raised."}
        />
        {db === "acme" ? <AcmeQueue /> : <ReposQueue />}
      </div>
      <Footer />
    </AppShell>
  );
}

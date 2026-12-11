import { useRef } from "react";
import { AppShell } from "@/components/AppShell";
import { DataNote } from "@/components/DataNote";
import { ExportButton } from "@/components/ExportButton";
import { Kicker } from "@/components/Kicker";
import { ListenButton } from "@/components/ListenButton";
import { briefFilename, briefMarkdown, briefSpeech, today, type Brief } from "@/lib/briefing";
import { useWorkspace } from "@/lib/workspace";
import { Footer } from "@/pages/landing/sections/Footer";
import { AcmeBriefing } from "./AcmeBriefing";
import { ReposBriefing } from "./ReposBriefing";
import { INTRO } from "./Terms";

/**
 * A day-one security briefing for the graph the reader has chosen: the headline, the crown jewels at risk, where
 * attackers start, what to fix first, and what must keep working. Each section is one live Cypher query; the button
 * at the top right saves the same answers as a Markdown file, with the Cypher as an appendix.
 */
export default function BriefingPage() {
  const [db] = useWorkspace();
  const brief = useRef<Brief | null>(null);
  const build = () => {
    const b = brief.current;
    if (!b) return "# Security briefing\n\nThe briefing had not loaded yet. Try again in a moment.\n";
    return briefMarkdown({ ...b, date: today(), origin: window.location.origin });
  };

  return (
    <AppShell
      title="Briefing"
      actions={<ExportButton label="Download brief (.md)" filename={briefFilename(db, today())} build={build} />}
    >
      <div className="mx-auto max-w-6xl space-y-8 px-6 py-12 md:px-10">
        <header className="max-w-4xl space-y-4">
          <Kicker label="Briefing" />
          <h1 className="font-display text-display-m text-snow">Day-one security briefing</h1>
          <p className="text-body-l text-ink-2">{INTRO}</p>
          <DataNote
            supports={["acme", "repos"]}
            what={db === "acme"
              ? "The briefing for the Acme example: people, laptops, GitHub Actions, AWS and two agents in one graph."
              : "The briefing for the account's public GitHub repositories, all in one graph."}
          />
          <div className="flex flex-wrap items-start gap-x-3 gap-y-1">
            <p className="pt-1.5 text-body-s text-ink-3">Hear the short version in your language</p>
            <ListenButton text={() => briefSpeech(brief.current)} label="The short version" />
          </div>
        </header>
        {/* Keyed by graph, so switching starts every query afresh instead of showing the other graph's answers. */}
        {db === "acme" ? <AcmeBriefing key="acme" briefRef={brief} /> : <ReposBriefing key="repos" briefRef={brief} />}
      </div>
      <Footer />
    </AppShell>
  );
}

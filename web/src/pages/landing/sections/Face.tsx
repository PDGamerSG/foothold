import { Kicker } from "@/components/Kicker";
import type { SiteData } from "@/lib/types";
import { capitalize, numberWord } from "@/lib/words";
import { ledgeLegend } from "../copy";
import { Heading, Section } from "./Section";

export function Face({ data }: { data: SiteData }) {
  const rows = ledgeLegend(data);
  return (
    <Section beat="face" labelledBy="face-title">
      <Kicker n="01" label="The face" />
      <Heading id="face-title">
        {capitalize(numberWord(rows.length))} ledges. <br className="max-md:hidden" />One graph.
      </Heading>
      <p className="mt-6 text-body-l text-ink-2">
        Each layer of the graph is a ledge: identities at the base, then AI agents, CI jobs and cloud principals, with the crown
        jewels at the summit. Every node is a hold, and every relationship found in the configuration is a rope between two holds.
      </p>
      <ul className="mt-10 border-b border-line">
        {rows.map((r) => (
          <li key={r.level} className="grid grid-cols-[2.5rem_5.5rem_1fr] items-baseline gap-x-3 border-t border-line py-3">
            <span className="label text-ink-4">{r.level}</span>
            <span className="text-heading-s text-snow">{r.name}</span>
            <span className="text-body-s text-ink-2">{r.detail}</span>
          </li>
        ))}
      </ul>
      <p className="label mt-6 text-ink-4">
        {data.stats.nodes} nodes · {data.stats.edges} relationships · stores/{data.scan.input}.rl
      </p>
    </Section>
  );
}

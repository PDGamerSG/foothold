import type { SiteData } from "@/lib/types";
import { capitalize, numberWord } from "@/lib/words";
import { ledgeLegend } from "../copy";
import { Heading, Section } from "./Section";

export function Face({ data }: { data: SiteData }) {
  const rows = ledgeLegend(data);
  return (
    <Section beat="face" labelledBy="face-title">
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
            <span className="text-body-s text-ink-3">{r.level}</span>
            <span className="text-heading-s text-snow">{r.name}</span>
            <span className="text-body-s text-ink-2">{r.detail}</span>
          </li>
        ))}
      </ul>
      <p className="mt-6 text-body-s text-ink-3">
        {data.stats.nodes} nodes and {data.stats.edges} relationships, read from{" "}
        <span className="font-mono text-code text-ink-2">stores/{data.scan.input}.rl</span>
      </p>
    </Section>
  );
}

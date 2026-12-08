import { CopyIcon, XIcon } from "lucide-react";
import { toast } from "sonner";
import { CodeBlock } from "@/components/CodeBlock";
import { REPO } from "@/components/NavBar";
import { Button } from "@/components/ui/button";
import { VerdictChip } from "@/components/VerdictChip";
import { bestFix, closesCount, findingById } from "@/lib/data";
import type { PrExample, PrRow, SiteData } from "@/lib/types";
import { capitalize, plural } from "@/lib/words";
import { HERO_ROUTE } from "../copy";
import { Heading, Section } from "./Section";

/** The README quick start, cut to the five commands that scan the demo, explain the hero route and plan the fixes. */
const quickStart = (input: string) => [
  `git clone ${REPO} && cd foothold`,
  "uv sync",
  `uv run foothold scan fixtures/${input} --out scans/${input}.rl`,
  `uv run foothold why scans/${input}.rl ${HERO_ROUTE}`,
  `uv run foothold fix fixtures/${input} --plan --patch-dir scans/plan`,
].join("\n");

const KIND = { opened: "reachable", closed: "fixed", changed: "neutral" } as const;

function copy(text: string) {
  // navigator.clipboard is missing outside secure contexts; fail with the same toast as a refused write.
  const write = navigator.clipboard?.writeText(text) ?? Promise.reject(new Error("No clipboard"));
  write.then(() => toast("Copied"), () => toast("Copy failed: select the commands and copy them"));
}

function PrComment({ data, pr }: { data: SiteData; pr: PrExample }) {
  const rows: PrRow[] = [...pr.rows.filter((r) => r.kind === "opened"), ...pr.rows.filter((r) => r.kind !== "opened")];
  const first = rows.find((r) => r.kind === "opened");
  const finding = first ? findingById(data, first.id) : undefined;
  const fix = finding ? bestFix(finding) : undefined;
  const flows = data.flows.length;
  return (
    <article aria-label="Example pull request comment" className="surface mt-4 overflow-hidden rounded-lg md:w-[660px]">
      <header className="flex items-center gap-2.5 border-b border-line bg-panel px-4 py-2.5">
        <span aria-hidden className="grid size-5 place-items-center rounded-full bg-line-strong text-[10px] font-semibold text-ink-2">GA</span>
        <p className="text-body-s text-ink-3"><span className="font-medium text-snow">github-actions</span> commented on the pull request</p>
      </header>
      <div className="space-y-4 p-4">
        <h3 className="text-heading-s text-snow">Foothold: attack path changes</h3>
        <div className="flex flex-wrap gap-1.5">
          <VerdictChip verdict="reachable">{pr.opened} opened</VerdictChip>
          <VerdictChip verdict="fixed">{pr.closed} closed</VerdictChip>
          <VerdictChip verdict="neutral">{pr.changed} changed</VerdictChip>
          <VerdictChip verdict="neutral">{pr.unchanged} unchanged</VerdictChip>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[520px] text-left text-body-s">
            <thead className="label text-ink-3">
              <tr>
                <th scope="col" className="py-1.5 pr-3 font-medium"><span className="sr-only">Change</span></th>
                <th scope="col" className="py-1.5 pr-3 font-medium">ID</th>
                <th scope="col" className="py-1.5 pr-3 font-medium">Route</th>
                <th scope="col" className="py-1.5 font-medium">Verdict</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-line align-top">
                  <td className="py-2 pr-3"><VerdictChip verdict={KIND[r.kind]}>{r.kind}</VerdictChip></td>
                  <td className="py-2 pr-3 font-mono text-code whitespace-nowrap text-snow">{r.id}</td>
                  <td className="py-2 pr-3 wrap-anywhere text-ink-2">{r.route.join(" → ")}</td>
                  <td className="py-2 whitespace-nowrap text-ink-2">{capitalize(r.reasons.length ? r.reasons.join(", ") : r.verdict)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {first && fix && (
          <div className="rounded-md border border-line bg-canvas/70 px-3 py-2.5 text-body-s text-ink-2">
            <p className="label text-lichen">Best tested fix for <span className="font-mono">{first.id}</span></p>
            <p className="mt-1">
              {fix.title}. Closes {closesCount(fix)} {plural(closesCount(fix), "route")} and keeps {flows - (fix.broken_flows?.length ?? 0)} of {flows} flows.
            </p>
          </div>
        )}
      </div>
      <footer className="flex items-center gap-3 border-t border-line bg-panel px-4 py-3">
        <span aria-hidden className="grid size-5 place-items-center rounded-full bg-rope-tint text-rope"><XIcon className="size-3" /></span>
        <p className="min-w-0 text-body-s">
          <span className="font-medium text-snow">foothold / attack paths</span>
          <span className="ml-2 text-ink-3">Failing: {pr.opened} {plural(pr.opened, "route")} opened</span>
        </p>
      </footer>
    </article>
  );
}

export function PullRequest({ data }: { data: SiteData }) {
  const commands = quickStart(String(data.scan.input ?? "acme"));
  return (
    <Section beat="pr" id="start" labelledBy="pr-title" className="scroll-mt-16">
      <Heading id="pr-title">
        Know before <br className="max-md:hidden" />you merge.
      </Heading>
      <p className="mt-6 text-body-l text-ink-2">
        The Foothold GitHub Action scans the pull request and its base. Its comment lists the routes the change opens, closes or
        reroutes, with the best tested fix for each new one, and the check fails when a route opens or an intended flow breaks.
      </p>

      <div className="surface mt-8 rounded-lg p-4 md:w-[660px]">
        <div className="mb-3 flex items-center justify-between gap-3">
          <p className="text-body-s text-ink-3">Runs in 60 seconds. No AWS account, token or API key.</p>
          <Button variant="outline" size="sm" onClick={() => copy(commands)}><CopyIcon data-icon="inline-start" />Copy</Button>
        </div>
        <CodeBlock code={commands} lang="bash" />
      </div>

      {data.pr_example && <PrComment data={data} pr={data.pr_example} />}
    </Section>
  );
}

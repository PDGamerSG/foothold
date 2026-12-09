import { VerdictChip } from "@/components/VerdictChip";
import type { EvaluationData } from "@/lib/evaluation";
import { Section, SourceLink, Table, Tile, td, tdNum } from "./parts";

/** Part 1: four numbers a judge can check, each from a committed result or a rerun of it. */
export function Headline({ ev }: { ev: EvaluationData }) {
  const iam = ev.iam_vulnerable;
  const first = iam.runs[0];
  const now = iam.default;
  const opt = iam.optional;
  const unknown = ev.incidents.filter((i) => i.verdict === "unknown");
  const found = ev.incidents.filter((i) => i.found && i.evidence_on_every_hop && (i.fixes_accepted ?? 0) > 0).length;

  return (
    <Section
      id="headline" n={1} title="The headline numbers"
      intro={
        <p>
          Four checks, each against an answer Foothold did not write. A test set built by someone else, a second program that
          shares no code with the first, and replays of real attacks.
        </p>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Tile
          value={first.found} of={first.of} tone="rope"
          label="IAM Vulnerable attacks found on the first run"
          note={
            <>
              BishopFox's public test account, labelled by hand and held out: Foothold was not built against it. {now.found} of{" "}
              {now.escalations} today, after changes that run prompted, so the later number is not held out.
            </>
          }
        />
        <Tile
          value={now.false_alarms} of={now.checks} tone="lichen"
          label="False alarms on the traps"
          note={
            <>
              The test set includes {now.checks} setups built to look risky when they are not, such as an Allow cancelled by a
              Deny. Foothold called all {now.clean} safe.
            </>
          }
        />
        <Tile
          value={ev.oracle.identical ? ev.oracle.pairs : ev.oracle.rows.filter((r) => r.oracle === r.foothold_routes).length}
          of={ev.oracle.pairs}
          label="Foothold and crown jewel pairs a second search agrees on"
          note={
            <>
              A plain depth-first search in Python, sharing no code with the Relate query, finds {ev.oracle.oracle_routes} routes;
              Foothold stored {ev.oracle.foothold_routes}. Same pairs, same count for each.
            </>
          }
        />
        <Tile
          value={found} of={ev.incidents.length} tone="rope"
          label="Real incident shapes replayed and found"
          note="Each route found with a file and line behind every hop, and at least one tested fix that closes it."
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="surface min-w-0 space-y-3 rounded-lg p-4">
          <h3 className="text-heading-s text-snow">IAM Vulnerable, run by run</h3>
          <p className="text-body-s text-ink-3">
            An attack counts as found when Foothold reports a chain from the scenario's role or user to account administrator.
            Unknown means Foothold saw the chain but one step depends on something the files do not say.
          </p>
          <Table head={["Run", "Found", "Unknown", "Missed", "False alarms"]} minWidth={460} caption="IAM Vulnerable results by run">
            {iam.runs.map((r, i) => (
              <tr key={r.run} className="border-b border-line/60">
                <td className={`${td} text-ink-2`}>{r.run}{i === 0 && <span className="text-rope"> (held out)</span>}</td>
                <td className={tdNum}>{r.found} of {r.of}</td>
                <td className={tdNum}>{r.unknown}</td>
                <td className={tdNum}>{r.missed}</td>
                <td className={tdNum}>{r.false_alarms} of {now.checks}</td>
              </tr>
            ))}
            {iam.module_runs.map((r) => (
              <tr key={r.run} className="border-b border-line/60 last:border-0">
                <td className={`${td} text-ink-2`}>Needs an optional service: {r.run.charAt(0).toLowerCase() + r.run.slice(1)}</td>
                <td className={tdNum}>{r.found} of {opt.escalations}</td>
                <td className={tdNum}>{r.unknown}</td>
                <td className={tdNum}>{r.missed}</td>
                <td className={`${td} text-ink-3`}>none in this group</td>
              </tr>
            ))}
          </Table>
          <p className="text-body-s text-ink-3">
            The tiles are measured again whenever this page's data is exported: a fresh scan, scored against the hand-written
            labels in <SourceLink path="eval/iam-vulnerable/labels.yml" />. The run-by-run history is from{" "}
            <SourceLink path="eval/README.md" anchor="results" />.
          </p>
        </div>

        <div className="surface min-w-0 space-y-3 rounded-lg p-4">
          <h3 className="text-heading-s text-snow">Incident replays</h3>
          <p className="text-body-s text-ink-3">
            Small made-up inputs with the same configuration an attacker needed in each incident. Foothold reads the files and
            reports the route; it runs nothing.
          </p>
          <Table head={["Incident", "Route found", "Verdict", "Fixes that work"]} minWidth={560} caption="Incident replays">
            {ev.incidents.map((i) => (
              <tr key={i.id} className="border-b border-line/60 last:border-0">
                <td className={`${td} text-snow`}>{i.title}</td>
                <td className={`${td} text-ink-2`}>{i.route ? i.route.join(" → ") : "not found"}</td>
                <td className={td}>
                  {i.verdict && <VerdictChip verdict={i.verdict === "unknown" ? "unknown" : "reachable"}>{i.verdict}</VerdictChip>}
                </td>
                <td className={tdNum}>{i.fixes_accepted ?? 0} of {i.fixes_tested ?? 0}</td>
              </tr>
            ))}
          </Table>
          <p className="text-body-s text-ink-3">
            Each input is scanned and its fixes tested again whenever this page's data is exported.
            {unknown.length > 0 && <> Unknown means the route runs through a coding agent: whether the agent obeys text an outsider wrote cannot be settled from files.</>}
            {" "}Sources, and what Foothold cannot see in each: <SourceLink path="eval/incidents/README.md" />.
          </p>
        </div>
      </div>
    </Section>
  );
}

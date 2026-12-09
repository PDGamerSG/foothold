import type { ReactNode } from "react";
import { VerdictChip } from "@/components/VerdictChip";
import { formatSeconds, rehearsalSummary, type EvaluationData, type NotFound } from "@/lib/evaluation";
import { formatMs } from "@/lib/live";
import { Section, SourceLink } from "./parts";

/** Why a labelled IAM Vulnerable attack was missed or left unknown, in plain words (eval/README.md, "What is left"). */
function why(s: NotFound): string {
  if (s.id === "privesc2") {
    return "The attack switches a policy back to an older version that grants more. The test account, as deployed, has only one version of that policy, and its own comment says it is not exploitable until someone adds another. Foothold reports no route; a unit test shows it finds one once an older admin version exists.";
  }
  if (s.id.startsWith("privesc-ssm")) {
    return "Running commands on a server through AWS Systems Manager works only if the server's agent is registered, and the test account's files do not say. Foothold reports the route as unknown, with that reason on the hop, instead of guessing.";
  }
  return "See the evaluation notes for this scenario.";
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <li className="surface min-w-0 space-y-2 rounded-lg p-4">
      <h3 className="text-heading-s text-snow">{title}</h3>
      <div className="space-y-2 text-body-s text-ink-2">{children}</div>
    </li>
  );
}

/** Part 5: what Foothold gets wrong or cannot see, from eval/README.md, said plainly. */
export function Limits({ ev }: { ev: EvaluationData }) {
  const iam = ev.iam_vulnerable;
  const first = iam.runs[0];
  const now = iam.default;
  const big = ev.scale.rows[ev.scale.rows.length - 1];
  const r = rehearsalSummary(ev.rehearsal.fixes);
  // Scenarios missed for the same reason share one explanation.
  const byReason = new Map<string, NotFound[]>();
  for (const s of iam.not_found) byReason.set(why(s), [...(byReason.get(why(s)) ?? []), s]);
  const groups = [...byReason];

  return (
    <Section
      id="limits" n={5} title="Known misses and limits"
      intro={<p>What Foothold got wrong on the tests above, and what it cannot see at all. Each one is in the evaluation notes with the details.</p>}
    >
      <ul className="grid gap-4 md:grid-cols-2">
        <Card title={`IAM Vulnerable: ${iam.not_found.length} of ${now.escalations + iam.optional.escalations} attacks not found`}>
          <ul className="space-y-3">
            {groups.map(([reason, items]) => (
              <li key={reason} className="space-y-1">
                {items.map((s) => (
                  <p key={s.id} className="flex flex-wrap items-center gap-2">
                    <VerdictChip verdict={s.outcome === "unknown" ? "unknown" : "neutral"}>{s.outcome}</VerdictChip>
                    <span className="font-mono text-code text-snow">{s.id}</span>
                    <span className="text-ink-3">{s.path}</span>
                  </p>
                ))}
                <p>{reason}</p>
              </li>
            ))}
          </ul>
        </Card>

        <Card title="Only the first run was held out">
          <p>
            The first run found {first.found} of {first.of} and showed two bugs in Foothold: a role could count user-only actions
            as raising its own rights, and trust inside one AWS account was read too strictly. Both were fixed, then date conditions
            and more AWS services were added. So {now.found} of {now.escalations} is measured on a test set Foothold had already
            seen; {first.found} of {first.of} is the clean number.
          </p>
        </Card>

        <Card title="One known over-count">
          <p>
            A user who may join any IAM group counts as able to escalate, without checking that some group actually grants more. It
            does not come up in this test set, but it could raise a false alarm on a real account.
          </p>
        </Card>

        <Card title="Agent routes are never called reachable">
          <p>
            Whether a coding agent obeys text an outsider wrote, in an issue or a pull request, cannot be settled from files. A route
            through such an agent is reported as unknown, never as reachable.
          </p>
        </Card>

        <Card title="A graph cut is not proof">
          <p>
            In part 3, deleting the fact a fix names disagreed with the rescan for {r.disagree} of {r.total} fixes, and{" "}
            {r.overclaim} of those would have accepted a fix that does not close the route. That is why fixes are proven by
            editing the files and scanning again.
          </p>
        </Card>

        <Card title="Testing fixes is slow on a big account">
          <p>
            Each candidate fix is checked by a full rescan, so on the {big.principals.toLocaleString("en-US")}-principal account one
            finding takes about {formatSeconds(big.fix_one_s)}. Finding routes stays fast ({formatMs(big.path_query_ms)}); proving fixes
            does not, yet.
          </p>
        </Card>

        <Card title="Replays copy the setup, not the attack">
          <p>
            The incident replays hold the configuration an attacker needed. Steps that live outside files are not seen: how a tag
            owner's credentials were stolen, cache poisoning between workflows, or what a package's code does once it runs.
          </p>
        </Card>

        <Card title="The layer test uses our own example">
          <p>
            Removing one input layer at a time from the Acme example shows how much each layer matters there. It is not a recall
            figure for real organisations, and it is not a comparison with another tool.
          </p>
        </Card>

        <Card title="The repositories graph reads workflow files only">
          <p>
            A route there ends at the secret, token, cloud role or runner a job holds. What that role can do inside the cloud is not
            scanned, and repository settings that may stop a run, such as environment approvals, are not seen.
          </p>
        </Card>
      </ul>
      <p className="text-body-s text-ink-3">
        Full notes, with every number and how to rerun it: <SourceLink path="eval/README.md" />.
      </p>
    </Section>
  );
}

import { ArrowRightIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "wouter";
import { AppShell } from "@/components/AppShell";
import { Kicker } from "@/components/Kicker";
import { Stat } from "@/components/Stat";
import { VerdictChip } from "@/components/VerdictChip";
import { Skeleton } from "@/components/ui/skeleton";
import { CLAIM_LABEL, loadMeetings, splitMentions, unplacedMentions, type Meeting, type MeetingsData, type Mention, type Utterance } from "@/lib/meetings";
import { nodeHref } from "@/lib/node";
import { cn } from "@/lib/utils";
import { plural } from "@/lib/words";
import { Footer } from "@/pages/landing/sections/Footer";

/** A node the sentence names, as a chip that opens the node in the graph. */
function MentionChip({ m, children }: { m: Mention; children: React.ReactNode }) {
  return (
    <Link
      href={nodeHref(m.key, "acme")} title={`${m.label || "Node"}: ${m.key}`}
      className="rounded-xs bg-lift px-1 py-px font-medium text-snow underline decoration-line-hover underline-offset-4 transition-colors hover:bg-lift-hover hover:decoration-snow"
    >
      {children}
    </Link>
  );
}

function Line({ u, target }: { u: Utterance; target: boolean }) {
  const rest = unplacedMentions(u.text, u.mentions);
  const flagged = u.contradicts.length > 0;
  return (
    <li
      id={u.id}
      className={cn(
        "grid scroll-mt-20 grid-cols-[4.5rem_minmax(0,1fr)] gap-x-4 gap-y-1 border-l-2 py-3 pr-2 pl-3 sm:grid-cols-[4.5rem_8rem_minmax(0,1fr)]",
        flagged ? "border-rope bg-rope-tint/40" : u.accepts.length ? "border-chalk" : "border-transparent",
        target && "ring-1 ring-line-hover ring-inset",
      )}
    >
      <a href={`#${u.id}`} className="font-mono text-code text-ink-3 tabular-nums hover:text-snow" title={`Link to ${u.id}`}>{u.start || "–"}</a>
      <p className="text-body-s font-medium text-snow">{u.speaker || "Unknown"}</p>
      <div className="col-span-2 min-w-0 space-y-2 sm:col-span-1">
        <p className="text-body-m wrap-anywhere text-ink-2">
          {splitMentions(u.text, u.mentions).map((s, i) => s.mention
            ? <MentionChip key={i} m={s.mention}>{s.text}</MentionChip>
            : <span key={i}>{s.text}</span>)}
        </p>
        {(rest.length > 0 || u.claim || flagged || u.accepts.length > 0) && (
          <div className="flex flex-wrap items-center gap-1.5">
            {u.claim && <VerdictChip verdict="neutral">{CLAIM_LABEL[u.claim]}</VerdictChip>}
            {flagged && (
              <Link href="/pulse" className="label inline-flex items-center gap-1 rounded-xs bg-rope-tint px-1.5 py-[3px] font-semibold text-rope ring-1 ring-rope/15 ring-inset hover:underline">
                Still reachable: {u.contradicts.join(", ")} <ArrowRightIcon aria-hidden className="size-3" />
              </Link>
            )}
            {u.accepts.length > 0 && (
              <Link href="/pulse" className="label inline-flex items-center gap-1 rounded-xs bg-chalk-tint px-1.5 py-[3px] text-chalk ring-1 ring-chalk/12 ring-inset hover:underline">
                Risk accepted: {u.accepts.join(", ")} <ArrowRightIcon aria-hidden className="size-3" />
              </Link>
            )}
            {rest.map((m) => <MentionChip key={m.key} m={m}>{m.name}</MentionChip>)}
          </div>
        )}
      </div>
    </li>
  );
}

function MeetingCard({ m, hash }: { m: Meeting; hash: string }) {
  const flagged = m.utterances.filter((u) => u.contradicts.length).length;
  return (
    <article className="surface min-w-0 space-y-5 rounded-lg p-5" aria-labelledby={`m-${m.id}`} id={m.id}>
      <header className="space-y-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id={`m-${m.id}`} className="text-heading-m text-snow">{m.title}</h2>
          <span className="font-mono text-code text-ink-3">{m.id}</span>
        </div>
        <dl className="flex flex-wrap gap-x-6 gap-y-1 text-body-s">
          <div className="flex gap-1.5"><dt className="text-ink-3">Date</dt><dd className="text-snow">{m.date || "Unknown"}</dd></div>
          {m.language && <div className="flex gap-1.5"><dt className="text-ink-3">Language</dt><dd className="text-snow">{m.language}</dd></div>}
          <div className="flex gap-1.5"><dt className="text-ink-3">Sentences</dt><dd className="text-snow tabular-nums">{m.utterances.length}</dd></div>
          {flagged > 0 && <div className="flex gap-1.5"><dt className="text-ink-3">The graph disagrees with</dt><dd className="text-rope tabular-nums">{flagged}</dd></div>}
        </dl>
        {m.attendees.length > 0 && (
          <p className="flex flex-wrap items-center gap-1.5 text-body-s">
            <span className="text-ink-3">Attendees</span>
            {m.attendees.map((a) => a.identity
              ? <Link key={a.name} href={nodeHref(a.identity, "acme")} className="rounded-xs bg-lift px-1.5 py-0.5 text-snow hover:bg-lift-hover">{a.name}</Link>
              : <span key={a.name} className="rounded-xs bg-lift px-1.5 py-0.5 text-ink-2">{a.name}</span>)}
          </p>
        )}
        {m.audio && (
          <audio controls preload="none" src={m.audio} className="w-full max-w-xl">
            Your browser cannot play this recording.
          </audio>
        )}
      </header>
      {m.utterances.length ? (
        <ol className="divide-y divide-line/60 border-t border-line" aria-label={`Transcript of ${m.title}`}>
          {m.utterances.map((u) => <Line key={u.id} u={u} target={hash === u.id} />)}
        </ol>
      ) : <p className="text-body-s text-ink-3">This call has no transcript.</p>}
      {m.source && <p className="label text-ink-3">Transcript file: <span className="font-mono text-code">{m.source}</span></p>}
    </article>
  );
}

/** Transcripts of security calls, each sentence linked to the graph nodes it names and the findings it talks about. */
export default function MeetingsPage() {
  const [d, setD] = useState<MeetingsData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hash, setHash] = useState(() => (typeof window === "undefined" ? "" : decodeURIComponent(window.location.hash.slice(1))));
  useEffect(() => {
    let live = true;
    loadMeetings()
      .then((v) => live && setD(v))
      .catch((e: unknown) => live && setError(e instanceof Error ? e.message : String(e)));
    const onHash = () => setHash(decodeURIComponent(window.location.hash.slice(1)));
    window.addEventListener("hashchange", onHash);
    return () => { live = false; window.removeEventListener("hashchange", onHash); };
  }, []);
  // A link to one sentence (/meetings#U-…) scrolls to it once the transcripts are on the page.
  useEffect(() => {
    if (!d || !hash) return;
    const id = requestAnimationFrame(() => document.getElementById(hash)?.scrollIntoView({ block: "center" }));
    return () => cancelAnimationFrame(id);
  }, [d, hash]);

  return (
    <AppShell title="Meetings">
      <div className="mx-auto max-w-6xl space-y-8 px-6 py-12 md:px-10">
        <header className="max-w-4xl space-y-4">
          <Kicker label="Meetings" />
          <h1 className="font-display text-display-m text-snow">What was said on security calls</h1>
          <p className="text-body-l text-ink-2">
            Transcripts of security calls are linked to the graph. Each name said on a call links to its node. So the team can see
            which call accepted a risk, and when, and spot a call that says a route was fixed while the graph still has it.
          </p>
        </header>
        {error ? (
          <div className="space-y-3 rounded-lg border border-line bg-raised px-5 py-8" role="status">
            <p className="text-heading-s text-snow">No meeting transcripts yet.</p>
            <p className="max-w-2xl text-body-s text-ink-2">
              This site was exported without <span className="font-mono text-code">meetings.json</span>, or the file could not be read
              ({error}). Run the site data export again to build it.
            </p>
          </div>
        ) : !d ? (
          <div className="space-y-4" aria-busy="true"><Skeleton className="h-24" /><Skeleton className="h-72" /></div>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-6 border-y border-line py-5 md:grid-cols-4">
              <Stat value={d.summary.meetings} label={plural(d.summary.meetings, "Call")} />
              <Stat value={d.summary.mentions} label="Names linked to the graph" />
              <Stat value={d.summary.contradictions} label="Said fixed, still in the graph" tone="rope" />
              <Stat value={d.summary.accepted_unrecorded} label="Accepted on a call, not written down" tone="rope" />
            </div>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-body-s text-ink-3">
              <span className="inline-flex items-center gap-2"><span aria-hidden className="h-4 w-0.5 bg-rope" />The graph still has a route this sentence calls fixed</span>
              <span className="inline-flex items-center gap-2"><span aria-hidden className="h-4 w-0.5 bg-chalk" />This sentence accepts a risk</span>
              <Link href="/pulse" className="inline-flex items-center gap-1 text-snow underline underline-offset-4">See every risk on Pulse <ArrowRightIcon aria-hidden className="size-3.5" /></Link>
            </div>
            {d.meetings.length ? (
              <div className="space-y-6">{d.meetings.map((m) => <MeetingCard key={m.id} m={m} hash={hash} />)}</div>
            ) : <p className="text-body-m text-ink-3">The meetings store has no calls.</p>}
            {d.store && <p className="label text-ink-3">Read from the store <span className="font-mono text-code">{d.store}</span>.</p>}
          </>
        )}
      </div>
      <Footer />
    </AppShell>
  );
}

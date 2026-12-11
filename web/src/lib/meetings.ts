// The Meetings page's data (web/public/data/meetings.json, written by scripts/export_site_data.py): transcripts of
// security calls, each sentence linked to the graph nodes it names and to the findings it claims are closed or accepts.

export type Claim = "closed" | "accepted" | "planned";

export interface Mention { key: string; name: string; label: string }

export interface Utterance {
  id: string; speaker: string; identity: string | null; start: string; text: string;
  claim: Claim | null; mentions: Mention[]; contradicts: string[]; accepts: string[];
}

export interface Attendee { name: string; identity: string | null }

export interface Meeting {
  id: string; title: string; date: string; language: string; attendees: Attendee[];
  source: string; audio: string | null; utterances: Utterance[];
}

export interface MeetingsData {
  store: string;
  summary: { meetings: number; utterances: number; mentions: number; contradictions: number; accepted_unrecorded: number };
  meetings: Meeting[];
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const str = (v: unknown, d = ""): string => (typeof v === "string" ? v : d);
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
const num = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const claim = (v: unknown): Claim | null => (v === "closed" || v === "accepted" || v === "planned" ? v : null);

function utterance(u: Record<string, unknown>): Utterance {
  return {
    id: str(u.id), speaker: str(u.speaker), identity: typeof u.identity === "string" ? u.identity : null,
    start: str(u.start), text: str(u.text), claim: claim(u.claim),
    mentions: (Array.isArray(u.mentions) ? u.mentions : []).filter(isRecord)
      .map((m) => ({ key: str(m.key), name: str(m.name), label: str(m.label) }))
      .filter((m) => m.key && m.name),
    contradicts: strs(u.contradicts), accepts: strs(u.accepts),
  };
}

/** The file as the page needs it, or null when it is not a meetings file. */
export function parseMeetings(raw: unknown): MeetingsData | null {
  if (!isRecord(raw) || !Array.isArray(raw.meetings)) return null;
  const meetings: Meeting[] = raw.meetings.filter(isRecord).map((m) => ({
    id: str(m.id), title: str(m.title, "Untitled call"), date: str(m.date), language: str(m.language),
    attendees: (Array.isArray(m.attendees) ? m.attendees : []).filter(isRecord)
      .map((a) => ({ name: str(a.name), identity: typeof a.identity === "string" ? a.identity : null }))
      .filter((a) => a.name),
    source: str(m.source), audio: typeof m.audio === "string" && m.audio ? m.audio : null,
    utterances: (Array.isArray(m.utterances) ? m.utterances : []).filter(isRecord).map(utterance),
  }));
  const s = isRecord(raw.summary) ? raw.summary : {};
  const all = meetings.flatMap((m) => m.utterances);
  return {
    store: str(raw.store),
    summary: {
      meetings: num(s.meetings) || meetings.length,
      utterances: num(s.utterances) || all.length,
      mentions: num(s.mentions) || all.reduce((n, u) => n + u.mentions.length, 0),
      contradictions: num(s.contradictions),
      accepted_unrecorded: num(s.accepted_unrecorded),
    },
    meetings,
  };
}

export async function loadMeetings(url = "/data/meetings.json"): Promise<MeetingsData> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`meetings.json: ${res.status}`);
  const m = parseMeetings(await res.json().catch(() => null));
  if (!m) throw new Error("meetings.json is not a meetings file");
  return m;
}

export type Segment = { text: string; mention?: Mention };

/** The ways a mention may be written in speech: its name, and its name without a note in brackets ("Sam"). */
export function spokenNames(m: Mention): string[] {
  const short = m.name.replace(/\s*\([^)]*\)\s*$/, "").trim();
  return [...new Set([m.name, short])].filter((n) => n.length >= 3);
}

const WORD = /[\p{L}\p{N}_-]/u;
/** Whether text[start, end) is a whole word or name, not part of a longer one ("preview" inside "gha-preview"). */
const whole = (text: string, start: number, end: number) => !WORD.test(text[start - 1] ?? "") && !WORD.test(text[end] ?? "");

/**
 * The text cut into plain runs and mentions, so each mention can be drawn as a link. Names are found without regard
 * to case and only as whole words; a longer name wins where two overlap, and each mention is linked once. A mention
 * not found in the text is left out of the segments (the page lists it after the text).
 */
export function splitMentions(text: string, mentions: Mention[]): Segment[] {
  const lower = text.toLowerCase();
  const spans: { start: number; end: number; mention: Mention }[] = [];
  const taken = (s: number, e: number) => spans.some((x) => s < x.end && e > x.start);
  const names = mentions.flatMap((m) => spokenNames(m).map((name) => ({ m, name: name.toLowerCase() })))
    .sort((x, y) => y.name.length - x.name.length);
  const placed = new Set<Mention>();
  for (const { m, name } of names) {
    if (placed.has(m)) continue;
    for (let i = lower.indexOf(name); i >= 0; i = lower.indexOf(name, i + 1)) {
      const end = i + name.length;
      if (whole(text, i, end) && !taken(i, end)) {
        spans.push({ start: i, end, mention: m });
        placed.add(m);
        break;
      }
    }
  }
  spans.sort((x, y) => x.start - y.start);
  const out: Segment[] = [];
  let at = 0;
  for (const sp of spans) {
    if (sp.start > at) out.push({ text: text.slice(at, sp.start) });
    out.push({ text: text.slice(sp.start, sp.end), mention: sp.mention });
    at = sp.end;
  }
  if (at < text.length || out.length === 0) out.push({ text: text.slice(at) });
  return out;
}

/** Mentions whose name does not appear in the text. */
export function unplacedMentions(text: string, mentions: Mention[]): Mention[] {
  const placed = new Set(splitMentions(text, mentions).flatMap((s) => (s.mention ? [s.mention] : [])));
  return mentions.filter((m) => !placed.has(m));
}

export const CLAIM_LABEL: Record<Claim, string> = { closed: "Says fixed", accepted: "Accepts risk", planned: "Plans a fix" };

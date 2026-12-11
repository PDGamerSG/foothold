import { describe, expect, it } from "vitest";
import { parseMeetings, splitMentions, spokenNames, unplacedMentions, type Mention } from "./meetings";

const ROLE: Mention = { key: "arn:aws:iam::111122223333:role/gha-preview", name: "gha-preview", label: "Principal" };
const PREVIEW: Mention = { key: "job:preview", name: "preview", label: "Job" };
const DB: Mention = { key: "secret:db", name: "db-password", label: "Resource" };

const FIXTURE = {
  store: "stores/example-meetings.rl",
  summary: { meetings: 1, utterances: 2, mentions: 2, contradictions: 1, accepted_unrecorded: 0 },
  meetings: [
    {
      id: "M-1", title: "Weekly security review", date: "2026-11-24", language: "Hinglish (code-mixed)",
      attendees: [{ name: "Priya", identity: "dev-priya" }, { name: "Arjun", identity: null }, { identity: "x" }],
      source: "fixtures/meetings/review.json", audio: null,
      utterances: [
        {
          id: "U-1", speaker: "Priya", identity: "dev-priya", start: "00:01:12",
          text: "gha-preview ka PassRole star wala permission hata diya, woh fixed hai.", claim: "closed",
          mentions: [ROLE, { key: "", name: "x" }], contradicts: ["F-1"], accepts: [],
        },
        { id: "U-2", speaker: "Arjun", start: "00:02:00", text: "Theek hai.", claim: "maybe" },
      ],
    },
  ],
};

describe("parseMeetings", () => {
  it("reads meetings, attendees and utterances and drops broken entries", () => {
    const m = parseMeetings(FIXTURE)!;
    expect(m.meetings).toHaveLength(1);
    expect(m.meetings[0].attendees).toEqual([{ name: "Priya", identity: "dev-priya" }, { name: "Arjun", identity: null }]);
    expect(m.meetings[0].audio).toBeNull();
    const [a, b] = m.meetings[0].utterances;
    expect(a).toMatchObject({ id: "U-1", claim: "closed", contradicts: ["F-1"], accepts: [], mentions: [ROLE] });
    expect(b).toMatchObject({ id: "U-2", claim: null, identity: null, mentions: [], contradicts: [], accepts: [] });
    expect(m.summary.contradictions).toBe(1);
  });
  it("rejects a file that is not a meetings file", () => {
    expect(parseMeetings(undefined)).toBeNull();
    expect(parseMeetings({ risks: [] })).toBeNull();
  });
  it("counts from the meetings when the summary is missing", () => {
    expect(parseMeetings({ meetings: FIXTURE.meetings })!.summary).toMatchObject({ meetings: 1, utterances: 2, mentions: 1 });
  });
});

describe("splitMentions", () => {
  it("cuts the text around each mention", () => {
    expect(splitMentions("gha-preview ka PassRole hata diya", [ROLE])).toEqual([
      { text: "gha-preview", mention: ROLE }, { text: " ka PassRole hata diya" },
    ]);
  });
  it("matches without regard to case and keeps the text's own spelling", () => {
    expect(splitMentions("The DB-Password leaked", [DB])).toEqual([
      { text: "The " }, { text: "DB-Password", mention: DB }, { text: " leaked" },
    ]);
  });
  it("lets the longer name win where two overlap", () => {
    const segs = splitMentions("gha-preview and preview", [PREVIEW, ROLE]);
    expect(segs).toEqual([
      { text: "gha-preview", mention: ROLE }, { text: " and " }, { text: "preview", mention: PREVIEW },
    ]);
  });
  it("finds a person by the name before the note in brackets, as a whole word only", () => {
    const sam: Mention = { key: "dev-sam", name: "Sam (frontend contractor laptop)", label: "Identity" };
    const token: Mention = { key: "sam-github", name: "sam-github", label: "Credential" };
    expect(splitMentions("Ab Sam ka sam-github token.", [sam, token])).toEqual([
      { text: "Ab " }, { text: "Sam", mention: sam }, { text: " ka " }, { text: "sam-github", mention: token }, { text: " token." },
    ]);
    expect(splitMentions("sam-github only", [sam])).toEqual([{ text: "sam-github only" }]);
    expect(spokenNames(sam)).toEqual(["Sam (frontend contractor laptop)", "Sam"]);
  });
  it("leaves the text whole when nothing matches", () => {
    expect(splitMentions("Theek hai.", [DB])).toEqual([{ text: "Theek hai." }]);
    expect(splitMentions("", [])).toEqual([{ text: "" }]);
    expect(unplacedMentions("Theek hai.", [DB])).toEqual([DB]);
    expect(unplacedMentions("db-password", [DB])).toEqual([]);
  });
});

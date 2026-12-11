// Read text aloud in an Indian language through the hosted query service: GET /speak/languages lists the voices,
// POST /speak translates the text and returns MP3 audio as base64. Every failure becomes a SpeakError with a plain
// message, so a page can say what went wrong and never breaks when the service is down.
import { API_BASE } from "./check";

/** The languages the service speaks, used when the list cannot be fetched. */
export const FALLBACK_LANGUAGES: Record<string, string> = {
  "en-IN": "English",
  "hi-IN": "हिन्दी (Hindi)",
  "bn-IN": "বাংলা (Bengali)",
  "ta-IN": "தமிழ் (Tamil)",
  "te-IN": "తెలుగు (Telugu)",
  "kn-IN": "ಕನ್ನಡ (Kannada)",
  "ml-IN": "മലയാളം (Malayalam)",
  "mr-IN": "मराठी (Marathi)",
  "gu-IN": "ગુજરાતી (Gujarati)",
  "pa-IN": "ਪੰਜਾਬੀ (Punjabi)",
  "od-IN": "ଓଡ଼ିଆ (Odia)",
};

/** The service reads at most this many characters at once. */
export const SPEAK_LIMIT = 2400;

export type SpeakCode = "unavailable" | "too_long" | "bad_language" | "upstream" | "unreachable" | "timeout" | "bad_response";

export class SpeakError extends Error {
  readonly code: SpeakCode;
  readonly status: number;
  constructor(code: SpeakCode, message: string, status = 0) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

/**
 * What the server offers. `available` is true or false when the server said so, and null when it did not answer:
 * the reader may still try, and gets a plain error if it fails.
 */
export interface SpeakLanguages { languages: Record<string, string>; available: boolean | null }

export interface Spoken { language: string; text: string; mime: string; audio: string }

type Fetch = typeof fetch;

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** The language list, or the built-in list when the server is down or answers something else. */
export async function fetchLanguages(fetchImpl: Fetch = fetch, base = API_BASE): Promise<SpeakLanguages> {
  try {
    const res = await fetchImpl(`${base}/speak/languages`);
    // An older server without the speech routes answers 404: it cannot speak.
    if (res.status === 404) return { languages: FALLBACK_LANGUAGES, available: false };
    if (!res.ok) return { languages: FALLBACK_LANGUAGES, available: null };
    const json: unknown = await res.json().catch(() => null);
    if (!isRecord(json)) return { languages: FALLBACK_LANGUAGES, available: null };
    const raw = isRecord(json.languages) ? json.languages : {};
    const languages = Object.fromEntries(Object.entries(raw).filter((e): e is [string, string] => typeof e[1] === "string" && e[1] !== ""));
    return {
      languages: Object.keys(languages).length ? languages : FALLBACK_LANGUAGES,
      available: typeof json.available === "boolean" ? json.available : null,
    };
  } catch {
    return { languages: FALLBACK_LANGUAGES, available: null };
  }
}

/** Text cut to the service's limit at the last sentence end that fits, or at a word if no sentence ends in range. */
export function clipForSpeech(text: string, limit = SPEAK_LIMIT): string {
  const t = text.replace(/\s+/g, " ").trim();
  if (t.length <= limit) return t;
  const head = t.slice(0, limit);
  const sentence = Math.max(head.lastIndexOf(". "), head.lastIndexOf("? "), head.lastIndexOf("! "), head.lastIndexOf("। "));
  if (sentence > limit / 2) return head.slice(0, sentence + 1);
  const word = head.lastIndexOf(" ");
  return (word > limit / 2 ? head.slice(0, word) : head).trim();
}

const MESSAGES: Record<SpeakCode, string> = {
  unavailable: "Listening is not available on this server.",
  too_long: "This text is too long to read aloud.",
  bad_language: "This language is not supported.",
  upstream: "The speech service did not answer. Try again in a moment.",
  unreachable: "The speech service is not reachable.",
  timeout: "The speech service did not answer in time.",
  bad_response: "The speech service sent back something that is not audio.",
};

/** A plain message for each error code; the server's own message is used when it sends one. */
export const speakMessage = (code: SpeakCode): string => MESSAGES[code];

/** Translate and speak `text`. Throws SpeakError. */
export async function speak(
  text: string, language: string,
  { fetchImpl = fetch, base = API_BASE, timeoutMs = 60000 }: { fetchImpl?: Fetch; base?: string; timeoutMs?: number } = {},
): Promise<Spoken> {
  const body = clipForSpeech(text);
  if (!body) throw new SpeakError("bad_response", "There is no text to read.");
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetchImpl(`${base}/speak`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: body, language }), signal: ctl.signal,
    });
  } catch {
    throw ctl.signal.aborted ? new SpeakError("timeout", MESSAGES.timeout) : new SpeakError("unreachable", MESSAGES.unreachable);
  } finally {
    clearTimeout(timer);
  }
  const json: unknown = await res.json().catch(() => null);
  if (!res.ok || (isRecord(json) && isRecord(json.error))) {
    if (res.status === 404) throw new SpeakError("unavailable", MESSAGES.unavailable, 404);
    const err = isRecord(json) && isRecord(json.error) ? json.error : {};
    const code = (typeof err.code === "string" && err.code in MESSAGES ? err.code : "upstream") as SpeakCode;
    const message = typeof err.message === "string" && err.message ? err.message : MESSAGES[code];
    throw new SpeakError(code, message, res.status);
  }
  if (!isRecord(json) || typeof json.audio !== "string" || !json.audio) throw new SpeakError("bad_response", MESSAGES.bad_response, res.status);
  return {
    language: typeof json.language === "string" ? json.language : language,
    text: typeof json.text === "string" ? json.text : body,
    mime: typeof json.mime === "string" ? json.mime : "audio/mpeg",
    audio: json.audio,
  };
}

/** Base64 to bytes, for the audio decoder. */
export function base64ToBytes(b64: string): Uint8Array<ArrayBuffer> {
  const bin = atob(b64.replace(/\s+/g, ""));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

const LANG_KEY = "foothold.listen.language";

/** The language the reader last chose, remembered across pages and visits. */
export function savedLanguage(): string {
  try { return localStorage.getItem(LANG_KEY) ?? "en-IN"; } catch { return "en-IN"; }
}
export function saveLanguage(code: string) {
  try { localStorage.setItem(LANG_KEY, code); } catch { /* storage blocked */ }
}

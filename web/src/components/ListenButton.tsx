import { LoaderCircleIcon, SquareIcon, Volume2Icon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  base64ToBytes, FALLBACK_LANGUAGES, fetchLanguages, saveLanguage, savedLanguage, speak, SpeakError, speakMessage, type SpeakLanguages,
} from "@/lib/speak";
import { cn } from "@/lib/utils";

/** The language list, fetched once per page load and shared by every Listen button. */
let languagesCheck: Promise<SpeakLanguages> | null = null;
let languagesKnown: SpeakLanguages | null = null;
function useLanguages(): SpeakLanguages | null {
  const [s, setS] = useState(languagesKnown);
  useEffect(() => {
    let live = true;
    languagesCheck ??= fetchLanguages().then((v) => (languagesKnown = v));
    languagesCheck.then((v) => live && setS(v));
    return () => { live = false; };
  }, []);
  return s;
}

/**
 * One sound at a time across the page. Audio plays through Web Audio, not an <audio> element: the site's
 * Content-Security-Policy allows media from its own origin only, so a data: or blob: source would be blocked.
 */
let ctx: AudioContext | null = null;
let current: { node: AudioBufferSourceNode; stop: () => void } | null = null;
function stopCurrent() {
  current?.stop();
  current = null;
}

type State = { status: "idle" } | { status: "loading" } | { status: "playing" } | { status: "error"; message: string; unavailable: boolean };

/**
 * Reads `text` aloud in the chosen Indian language. The server translates it first. `text` may be a function, read
 * on click, for pages whose text is still loading when the button is drawn.
 */
export function ListenButton({ text, label = "Listen", className, size = "sm" }: {
  text: string | (() => string); label?: string; className?: string; size?: "xs" | "sm";
}) {
  const langs = useLanguages();
  const [lang, setLang] = useState(savedLanguage);
  const [state, setState] = useState<State>({ status: "idle" });
  const mine = useRef<AudioBufferSourceNode | null>(null);
  const run = useRef(0);

  // Leaving the page stops this button's sound and forgets a request still on its way.
  useEffect(() => () => {
    run.current += 1;
    if (current && current.node === mine.current) stopCurrent();
  }, []);

  const languages = langs?.languages ?? FALLBACK_LANGUAGES;
  const unavailable = langs?.available === false || (state.status === "error" && state.unavailable);
  const choice = lang in languages ? lang : "en-IN" in languages ? "en-IN" : Object.keys(languages)[0];

  const stop = () => {
    run.current += 1;
    if (current && current.node === mine.current) stopCurrent();
    setState({ status: "idle" });
  };

  const play = async () => {
    const id = ++run.current;
    const body = typeof text === "function" ? text() : text;
    setState({ status: "loading" });
    try {
      // Created on the click, so the browser lets it play.
      ctx ??= new AudioContext();
      if (ctx.state === "suspended") await ctx.resume();
      const spoken = await speak(body, choice);
      if (id !== run.current) return;
      const buffer = await ctx.decodeAudioData(base64ToBytes(spoken.audio).buffer);
      if (id !== run.current) return;
      stopCurrent();
      const node = ctx.createBufferSource();
      node.buffer = buffer;
      node.connect(ctx.destination);
      mine.current = node;
      const done = () => {
        if (current?.node === node) current = null;
        if (id === run.current) setState({ status: "idle" });
      };
      node.onended = done;
      current = { node, stop: () => { node.onended = null; try { node.stop(); } catch { /* not started */ } done(); } };
      node.start();
      setState({ status: "playing" });
    } catch (e) {
      if (id !== run.current) return;
      const err = e instanceof SpeakError ? e : null;
      setState({
        status: "error",
        message: err ? err.message : "This browser could not play the audio.",
        unavailable: err?.code === "unavailable",
      });
    }
  };

  const busy = state.status === "loading";
  const tip = unavailable ? speakMessage("unavailable") : undefined;
  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)}>
      <div className="flex flex-wrap items-center gap-1.5">
        <label className="min-w-0">
          <span className="sr-only">Language to listen in</span>
          <select
            value={choice} disabled={busy || unavailable}
            onChange={(e) => { setLang(e.target.value); saveLanguage(e.target.value); }}
            className={cn(
              "max-w-[11rem] min-w-0 truncate rounded-md border border-line-strong bg-raised px-2 text-body-s text-snow hover:border-line-hover disabled:opacity-45",
              size === "xs" ? "h-6 text-label" : "h-8",
            )}
          >
            {Object.entries(languages).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select>
        </label>
        {state.status === "playing" ? (
          <Button variant="outline" size={size} onClick={stop} aria-label={`Stop reading ${label.toLowerCase()}`}>
            <SquareIcon />Stop
          </Button>
        ) : (
          <Button
            variant="outline" size={size} onClick={play} disabled={busy || unavailable} title={tip}
            aria-label={label === "Listen" ? "Listen" : `Listen: ${label}`}
          >
            {busy ? <LoaderCircleIcon className="animate-spin motion-reduce:animate-none" /> : <Volume2Icon />}
            {busy ? "Preparing audio…" : "Listen"}
          </Button>
        )}
      </div>
      <p className="text-label text-ink-3 empty:hidden" role="status" aria-live="polite">
        {unavailable ? speakMessage("unavailable") : state.status === "error" ? state.message : ""}
      </p>
    </div>
  );
}

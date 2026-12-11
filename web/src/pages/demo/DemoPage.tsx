import {
  ChevronLeftIcon, ChevronRightIcon, ExpandIcon, PauseIcon, PlayIcon, RotateCcwIcon, SubtitlesIcon, XIcon,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link, useLocation, useSearch } from "wouter";
import { AppShell } from "@/components/AppShell";
import { CodeBlock } from "@/components/CodeBlock";
import { Kicker } from "@/components/Kicker";
import { Button, buttonVariants } from "@/components/ui/button";
import { loadScenarios, type Scenario } from "@/lib/check";
import { useSite } from "@/lib/DataProvider";
import { useReducedMotion } from "@/lib/motion";
import { cn } from "@/lib/utils";
import { Footer } from "@/pages/landing/sections/Footer";
import { SceneView } from "./Scenes";
import { at, clock, narration, SCENES, sceneFromSearch, startOf, TOTAL_SECONDS } from "./script";

/** The recorded agent edit the demo shows (web/public/data/scenarios.json). */
const AGENT_SCENARIO = "new-mcp-server";

function useScenario(): Scenario | null {
  const [s, setS] = useState<Scenario | null>(null);
  useEffect(() => {
    let live = true;
    loadScenarios().then((all) => { if (live) setS(all.find((x) => x.id === AGENT_SCENARIO) ?? null); }).catch(() => {});
    return () => { live = false; };
  }, []);
  return s;
}

/**
 * The clock behind the player: seconds into the demo, advanced by requestAnimationFrame while playing. It stops at the
 * end. The scene in the address follows the clock, so a link can open any scene.
 */
function usePlayer(initial: number) {
  const [pos, setPos] = useState(initial);
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return;
    // Time-based, not frame-based: a hidden or throttled tab still keeps real time.
    let last = performance.now();
    const id = setInterval(() => {
      const now = performance.now();
      const dt = (now - last) / 1000;
      last = now;
      setPos((p) => {
        const next = p + dt;
        if (next >= TOTAL_SECONDS) { setPlaying(false); return TOTAL_SECONDS; }
        return next;
      });
    }, 50);
    return () => clearInterval(id);
  }, [playing]);
  const play = useCallback(() => {
    setPos((p) => (p >= TOTAL_SECONDS - 0.01 ? 0 : p));
    setPlaying(true);
  }, []);
  return { pos, setPos, playing, setPlaying, play };
}

/** The scene is drawn on a fixed 1280 x 720 canvas and scaled to the stage, like a slide: it reads the same at any size. */
const CANVAS = { w: 1280, h: 720 };
function useFit(ref: React.RefObject<HTMLDivElement | null>): number {
  const [k, setK] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setK(Math.min(e.contentRect.width / CANVAS.w, e.contentRect.height / CANVAS.h)));
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return k;
}

function Player({ record }: { record: boolean }) {
  const { data } = useSite();
  const scenario = useScenario();
  const search = useSearch();
  const [, navigate] = useLocation();
  const reduced = useReducedMotion();
  const lines = useMemo(() => narration(data), [data]);
  const { pos, setPos, playing, setPlaying, play } = usePlayer(startOf(sceneFromSearch(search)));
  const [captions, setCaptions] = useState(true);
  const stage = useRef<HTMLDivElement>(null);
  const { index, t } = at(pos);
  const scene = SCENES[index];
  // Before the first play, the first scene stands complete behind the play button, as a poster.
  const shown = reduced || (!playing && pos === 0) ? 1 : t;

  // Keep ?scene= in step with the player, without adding history entries.
  useEffect(() => {
    const params = new URLSearchParams(search);
    if (params.get("scene") === scene.id) return;
    params.set("scene", scene.id);
    navigate(`/demo?${params}`, { replace: true });
  }, [scene.id, search, navigate]);

  // In recording mode the demo starts on its own after a short beat, for a clean screen capture.
  useEffect(() => {
    if (!record) return;
    const id = setTimeout(play, 1200);
    return () => clearTimeout(id);
  }, [record, play]);

  const goScene = useCallback((i: number) => setPos(startOf(Math.min(Math.max(i, 0), SCENES.length - 1))), [setPos]);
  const toggle = useCallback(() => (playing ? setPlaying(false) : play()), [playing, play, setPlaying]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))) return;
      if (e.key === " " || e.key === "k") { e.preventDefault(); toggle(); }
      else if (e.key === "ArrowRight") goScene(index + 1);
      else if (e.key === "ArrowLeft") goScene(t > 0.15 ? index : index - 1);
      else if (e.key === "c") setCaptions((c) => !c);
      else if (e.key === "Escape" && record) navigate("/demo", { replace: true });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle, goScene, index, t, record, navigate]);

  const fullscreen = () => {
    const el = stage.current;
    if (!el) return;
    if (document.fullscreenElement) void document.exitFullscreen();
    else void el.requestFullscreen?.();
  };

  const k = useFit(stage);
  const player = (
    <div className={cn("space-y-3", record && "fixed inset-0 z-[100] flex flex-col justify-center bg-canvas p-6")}>
      <div
        ref={stage}
        className="relative mx-auto aspect-video w-full overflow-hidden rounded-xl border border-line-strong bg-canvas"
        style={record ? { maxWidth: "calc((100vh - 3rem) * 16 / 9)" } : undefined}
        aria-roledescription="demo player"
        aria-label={`Scene ${index + 1} of ${SCENES.length}: ${scene.title}`}
      >
        <div className="absolute top-0 left-0 origin-top-left" style={{ width: CANVAS.w, height: CANVAS.h, transform: `scale(${k})`, visibility: k ? "visible" : "hidden" }}>
          <div key={scene.id} className="absolute inset-0 animate-in px-14 pt-12 pb-32 fade-in duration-300 motion-reduce:animate-none">
            <SceneView id={scene.id} data={data} scenario={scenario} t={shown} />
          </div>
          {captions && (
            <p aria-live="polite" className="absolute inset-x-14 bottom-8 rounded-lg bg-snow/90 px-6 py-3 text-center text-[21px] leading-snug text-canvas">
              {lines[scene.id]}
            </p>
          )}
        </div>
        <div className="absolute inset-x-0 top-0 h-1 bg-line">
          <div className="h-full bg-rope" style={{ width: `${(pos / TOTAL_SECONDS) * 100}%` }} />
        </div>
        {!playing && pos === 0 && !record && (
          <button
            type="button" onClick={play}
            className="absolute inset-0 grid place-items-center bg-canvas/30 transition-colors hover:bg-canvas/20"
            aria-label="Play the demo"
          >
            <span className="flex items-center gap-3 rounded-full bg-rope-fill px-6 py-3 text-heading-s text-on-rope shadow-lg">
              <PlayIcon className="size-5" aria-hidden />Play the {clock(TOTAL_SECONDS)} demo
            </span>
          </button>
        )}
        {record && (
          <button type="button" onClick={() => navigate("/demo", { replace: true })} className="absolute top-3 right-3 rounded-full p-1.5 text-ink-4 hover:text-ink-2" aria-label="Leave recording mode">
            <XIcon className="size-4" />
          </button>
        )}
      </div>

      {!record && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" onClick={toggle} aria-label={playing ? "Pause" : "Play"}>
              {playing ? <PauseIcon data-icon="inline-start" /> : <PlayIcon data-icon="inline-start" />}{playing ? "Pause" : pos >= TOTAL_SECONDS ? "Replay" : "Play"}
            </Button>
            <Button size="sm" variant="outline" onClick={() => goScene(index - 1)} disabled={index === 0} aria-label="Previous scene"><ChevronLeftIcon /></Button>
            <Button size="sm" variant="outline" onClick={() => goScene(index + 1)} disabled={index === SCENES.length - 1} aria-label="Next scene"><ChevronRightIcon /></Button>
            <Button size="sm" variant="ghost" onClick={() => { setPlaying(false); setPos(0); }} aria-label="Restart"><RotateCcwIcon /></Button>
            <span className="ml-1 font-mono text-[0.8rem] text-ink-3 tabular-nums">{clock(pos)} / {clock(TOTAL_SECONDS)}</span>
            <span className="ml-auto flex gap-1">
              <Button size="sm" variant={captions ? "secondary" : "ghost"} onClick={() => setCaptions((c) => !c)} aria-pressed={captions} aria-label="Captions"><SubtitlesIcon /></Button>
              <Button size="sm" variant="ghost" onClick={fullscreen} aria-label="Full screen"><ExpandIcon /></Button>
            </span>
          </div>
          <ol className="grid grid-cols-11 gap-1" aria-label="Scenes">
            {SCENES.map((s, i) => {
              const fill = i < index ? 1 : i > index ? 0 : t;
              return (
                <li key={s.id} style={{ gridColumn: "span 1" }}>
                  <button type="button" onClick={() => goScene(i)} className="group w-full text-left" aria-current={i === index ? "step" : undefined}>
                    <span className="block h-1 overflow-hidden rounded-full bg-line">
                      <span className="block h-full bg-rope" style={{ width: `${fill * 100}%` }} />
                    </span>
                    <span className={cn("mt-1.5 hidden truncate text-[0.72rem] group-hover:text-snow sm:block", i === index ? "text-snow" : "text-ink-3")}>{s.title}</span>
                  </button>
                </li>
              );
            })}
          </ol>
          <p className="text-body-s text-ink-3">
            Space plays or pauses, arrow keys change scene, C turns captions on or off. Every number comes from the committed
            scan of Acme, a made-up company. <Link href="/demo?record=1" className="underline underline-offset-2 hover:text-snow">Recording mode</Link> fills
            the window and starts on its own, for a screen capture.
          </p>
        </div>
      )}
    </div>
  );
  // Recording mode covers the whole window, above the app frame.
  return record ? createPortal(player, document.body) : player;
}

const SETUP: { title: string; what: string; code: string; lang: "bash" | "json" }[] = [
  {
    title: "1. Describe what matters",
    what: "A short foothold.yml names the crown jewels to protect and the intended flows that must keep working. Identities are declared in identities.yml, so nothing is read from a laptop.",
    lang: "bash",
    code: `crown_jewels:
  - arn: arn:aws:s3:::acme-prod-customer-data
    actions: ["s3:GetObject", "s3:ListBucket"]
intended_flows:
  - id: deploy-api
    from: acme/api:.github/workflows/deploy.yml#deploy
    action: lambda:UpdateFunctionCode
    resource: arn:aws:lambda:us-east-1:111122223333:function:prod-api`,
  },
  {
    title: "2. Scan, explain and fix on your machine",
    what: "One command builds the Relate store; the others read it. No network use in scan, diff, fix or gate.",
    lang: "bash",
    code: `uv run foothold scan infra/foothold --out foothold.rl
uv run foothold why foothold.rl F-5b7793      # every hop, with file and line
uv run foothold fix infra/foothold --plan     # tested patches, verified together`,
  },
  {
    title: "3. Check every pull request",
    what: "The composite Action scans the base and the head, comments the change with the tested fix, and fails when a route opens or an intended flow breaks.",
    lang: "bash",
    code: `- uses: PDGamerSG/foothold@v0.2.0   # or pin the commit SHA
  with:
    input: infra/foothold
    sarif: true`,
  },
  {
    title: "4. Guard coding agents",
    what: "The same check as a pre-edit hook. Claude Code, Codex and Gemini CLI are supported; an edit that opens a route is denied with the reason.",
    lang: "bash",
    code: `uv run foothold gate infra/foothold --print-config            # Claude Code
uv run foothold gate infra/foothold --agent codex --print-config`,
  },
];

function Setup() {
  return (
    <section aria-labelledby="workflow" className="space-y-6">
      <div className="space-y-2">
        <h2 id="workflow" className="text-heading-m text-snow">The workflow, step by step</h2>
        <p className="max-w-3xl text-body-m text-ink-2">
          What a team adds to a repository to get the check above. The same scanner and the same graph answer at every step.
        </p>
      </div>
      <ol className="grid gap-4 md:grid-cols-2">
        {SETUP.map((s) => (
          <li key={s.title} className="surface min-w-0 space-y-3 rounded-lg p-5">
            <h3 className="text-heading-s text-snow">{s.title}</h3>
            <p className="text-body-s text-ink-3">{s.what}</p>
            <CodeBlock code={s.code} lang={s.lang} />
          </li>
        ))}
      </ol>
      <p className="text-body-s text-ink-3">
        Full reference: <a className="underline underline-offset-2 hover:text-snow" href="https://github.com/PDGamerSG/foothold/blob/main/docs/cli.md">command-line guide</a>,{" "}
        <a className="underline underline-offset-2 hover:text-snow" href="https://github.com/PDGamerSG/foothold/blob/main/docs/pull-request-check.md">pull request check</a>,{" "}
        <a className="underline underline-offset-2 hover:text-snow" href="https://github.com/PDGamerSG/foothold/blob/main/docs/agents.md">agents</a>.
      </p>
    </section>
  );
}

function Script() {
  const { data } = useSite();
  const lines = narration(data);
  return (
    <section aria-labelledby="script" className="space-y-4">
      <h2 id="script" className="text-heading-m text-snow">What the demo says</h2>
      <ol className="grid gap-x-8 gap-y-3 md:grid-cols-2">
        {SCENES.map((s, i) => (
          <li key={s.id} className="border-t border-line pt-3">
            <Link href={`/demo?scene=${s.id}`} className="text-heading-s text-snow hover:text-rope">
              <span className="mr-2 font-mono text-[0.8rem] text-ink-3">{clock(startOf(i))}</span>{s.title}
            </Link>
            <p className="mt-1 text-body-s text-ink-3">{lines[s.id]}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}

export default function DemoPage() {
  const search = useSearch();
  const record = new URLSearchParams(search).get("record") === "1";
  return (
    <AppShell title="Watch the demo">
      <div className="mx-auto max-w-6xl space-y-14 px-6 py-12 md:px-10">
        <header className="space-y-3">
          <Kicker label="Watch the demo" />
          <h1 className="max-w-4xl font-display text-display-m text-snow">What Foothold does, in two minutes</h1>
          <p className="max-w-3xl text-body-l text-ink-2">
            A self-playing walkthrough built from the real scan: the problem, the graph, a route with its evidence, tested fixes,
            the pull request check, a coding agent stopped mid-edit, and where it all runs.
          </p>
        </header>
        <Player record={record} />
        <Setup />
        <Script />
        <section className="surface flex flex-col gap-4 rounded-lg p-6 md:flex-row md:items-center md:justify-between">
          <div className="space-y-1">
            <h2 className="text-heading-m text-snow">What comes next</h2>
            <p className="text-body-s text-ink-3">What is shipped, what is being built, and what is planned after the hackathon.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Link href="/roadmap" className={buttonVariants()}>See the roadmap</Link>
            <Link href="/tour" className={buttonVariants({ variant: "outline" })}>Take the tour</Link>
          </div>
        </section>
      </div>
      <Footer />
    </AppShell>
  );
}

import { useEffect, useState } from "react";
import { createHighlighterCore, type HighlighterCore } from "shiki/core";
import { createJavaScriptRegexEngine } from "shiki/engine/javascript";

let hl: Promise<HighlighterCore> | null = null;
const theme = {
  // The palette tokens (styles/index.css) as hex: shiki needs literal colours. Comments use ink-3, which keeps 4.5:1.
  name: "ascent-night", type: "dark" as const,
  colors: { "editor.background": "#15120f", "editor.foreground": "#c4bcb3" },
  tokenColors: [
    { scope: ["markup.inserted"], settings: { foreground: "#f7f3ec" } },
    { scope: ["markup.deleted"], settings: { foreground: "#f2573b" } },
    { scope: ["keyword", "storage", "support.function"], settings: { foreground: "#f1ece4" } },
    { scope: ["string"], settings: { foreground: "#f6a184" } },
    { scope: ["comment"], settings: { foreground: "#9c948b" } },
    { scope: ["variable", "entity.name"], settings: { foreground: "#f2573b" } },
  ],
};
function highlighter() {
  hl ??= createHighlighterCore({
    themes: [theme],
    langs: [import("@shikijs/langs/diff"), import("@shikijs/langs/cypher"), import("@shikijs/langs/shellscript"), import("@shikijs/langs/json")],
    engine: createJavaScriptRegexEngine(),
  });
  return hl;
}

export function CodeBlock({ code, lang, className }: { code: string; lang: "diff" | "cypher" | "bash" | "json"; className?: string }) {
  const [html, setHtml] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    highlighter().then((h) => live && setHtml(h.codeToHtml(code, { lang: lang === "bash" ? "shellscript" : lang, theme: "ascent-night" })));
    return () => { live = false; };
  }, [code, lang]);
  return html
    ? <div className={`dark overflow-x-auto rounded-md border border-line font-mono text-code shadow-[inset_0_1px_3px_rgb(0_0_0/0.35)] [&_pre]:bg-canvas! [&_pre]:p-3.5 ${className ?? ""}`} dangerouslySetInnerHTML={{ __html: html }} />
    : <pre className={`dark overflow-x-auto rounded-md border border-line bg-canvas p-3.5 font-mono text-code text-ink-2 shadow-[inset_0_1px_3px_rgb(0_0_0/0.35)] ${className ?? ""}`}>{code}</pre>;
}

import { useEffect, useState } from "react";
import { createHighlighterCore, type HighlighterCore } from "shiki/core";
import { createJavaScriptRegexEngine } from "shiki/engine/javascript";

let hl: Promise<HighlighterCore> | null = null;
const theme = {
  name: "ascent-night", type: "dark" as const,
  colors: { "editor.background": "#0b0d0c", "editor.foreground": "#a9afa8" },
  tokenColors: [
    { scope: ["markup.inserted"], settings: { foreground: "#b9c97b" } },
    { scope: ["markup.deleted"], settings: { foreground: "#ff5b23" } },
    { scope: ["keyword", "storage", "support.function"], settings: { foreground: "#f2f1ea" } },
    { scope: ["string"], settings: { foreground: "#b9c97b" } },
    { scope: ["comment"], settings: { foreground: "#59635d" } },
    { scope: ["variable", "entity.name"], settings: { foreground: "#e8c547" } },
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
    ? <div className={`overflow-x-auto rounded-sm border border-line font-mono text-code [&_pre]:bg-canvas! [&_pre]:p-3 ${className ?? ""}`} dangerouslySetInnerHTML={{ __html: html }} />
    : <pre className={`overflow-x-auto rounded-sm border border-line bg-canvas p-3 font-mono text-code text-ink-2 ${className ?? ""}`}>{code}</pre>;
}

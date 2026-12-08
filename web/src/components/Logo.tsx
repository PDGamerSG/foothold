import type { MouseEvent } from "react";
import { Link, useLocation } from "wouter";

/** The wordmark. It always leads to the home page; on the home page it scrolls back to the top. */
export function Logo() {
  const [loc] = useLocation();
  const toTop = (e: MouseEvent) => {
    if (loc !== "/") return;
    e.preventDefault();
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
  };
  return (
    <Link href="/" onClick={toTop} className="inline-flex items-center gap-2.5 rounded-xs text-snow" aria-label="Foothold home">
      <svg width="22" height="22" viewBox="0 0 22 22" fill="none" aria-hidden>
        <path d="M2 19.5C4.5 13 8 9.5 11 9.5S17.5 13 20 19.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
        <path d="M5.5 19.5C7.2 15.2 9.1 13.4 11 13.4S14.8 15.2 16.5 19.5" stroke="currentColor" strokeOpacity=".55" strokeWidth="1.5" strokeLinecap="round" />
        <path d="M6.5 6.5C8 3.8 9.5 2.5 11 2.5S14 3.8 15.5 6.5" stroke="currentColor" strokeOpacity=".3" strokeWidth="1.5" strokeLinecap="round" />
        <circle cx="11" cy="19" r="2.2" fill="var(--color-rope)" />
      </svg>
      <span className="font-display text-[1.375rem] leading-none tracking-[0.005em]">Foothold</span>
    </Link>
  );
}

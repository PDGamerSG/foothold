import { useEffect, useRef, useState } from "react";

/** Continuous beat index: element i with data-beat is at the viewport centre when the value is i. */
export function useScrollBeat(): { current: number } {
  const beat = useRef({ current: 0 }).current;
  useEffect(() => {
    const els = () => [...document.querySelectorAll<HTMLElement>("[data-beat]")];
    const update = () => {
      const list = els();
      if (!list.length) return;
      const mid = window.innerHeight / 2;
      const centres = list.map((el) => { const r = el.getBoundingClientRect(); return r.top + r.height / 2; });
      if (mid <= centres[0]) { beat.current = 0; return; }
      for (let i = 0; i < centres.length - 1; i++) {
        if (mid <= centres[i + 1]) { beat.current = i + (mid - centres[i]) / (centres[i + 1] - centres[i]); return; }
      }
      beat.current = list.length - 1;
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => { window.removeEventListener("scroll", update); window.removeEventListener("resize", update); };
  }, [beat]);
  return beat;
}

export const CUT_ON = 5.5;
export const CUT_OFF = 5.2;

/**
 * The few discrete things the DOM needs from the beat, as React state: the nearest whole beat (which pitch card is
 * active) and whether the cut is applied (on past 5.5, off below 5.2, so it does not flicker at one scroll position).
 * Read once per frame after scrolling, so it sees the value useScrollBeat has just written.
 */
export function useBeatSnap(beat: { current: number }): { index: number; cut: boolean } {
  const [snap, setSnap] = useState({ index: 0, cut: false });
  useEffect(() => {
    let raf = 0;
    const read = () => {
      raf = 0;
      const b = beat.current;
      setSnap((prev) => {
        const index = Math.round(b);
        const cut = prev.cut ? b > CUT_OFF : b > CUT_ON;
        return prev.index === index && prev.cut === cut ? prev : { index, cut };
      });
    };
    const schedule = () => { if (!raf) raf = requestAnimationFrame(read); };
    schedule();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
    };
  }, [beat]);
  return snap;
}

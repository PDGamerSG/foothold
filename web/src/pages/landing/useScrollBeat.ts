import { useEffect, useRef, useState } from "react";
import { beatAt, beatIndex, type BeatMark } from "./beats";

/**
 * Continuous beat index: the element marked data-beat="name" is at the viewport centre when the value is
 * BEATS.indexOf(name). Keyed by name, so a section that is missing does not shift the beats after it.
 */
export function useScrollBeat(): { current: number } {
  const beat = useRef({ current: 0 }).current;
  useEffect(() => {
    const update = () => {
      const marks: BeatMark[] = [];
      for (const el of document.querySelectorAll<HTMLElement>("[data-beat]")) {
        const b = beatIndex(el.dataset.beat);
        if (b < 0) continue;
        const r = el.getBoundingClientRect();
        marks.push({ beat: b, centre: r.top + r.height / 2 });
      }
      if (marks.length) beat.current = beatAt(window.innerHeight / 2, marks);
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

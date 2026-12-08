import { useEffect } from "react";
import { useExplore } from "@/lib/explore-store";

/** ← → step pitches, F toggles the cut (and moves to the cut pitch), Escape clears the route. */
export function useExploreKeys(hops: number, cutPitch: number | null) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return; // leave ⌘F, ⌘← and friends to the browser
      if (e.target instanceof HTMLElement && e.target.closest("input, textarea, [contenteditable], [role=dialog], [data-slot=toggle-group]")) return;
      const s = useExplore.getState();
      if (!s.route) return;
      if (e.key === "ArrowRight") { s.step(1, hops); e.preventDefault(); }
      else if (e.key === "ArrowLeft") { s.step(-1, hops); e.preventDefault(); }
      else if (e.key.toLowerCase() === "f") { if (cutPitch !== null) s.set(s.cut ? { cut: false } : { cut: true, pitch: cutPitch }); }
      else if (e.key === "Escape") s.select(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [hops, cutPitch]);
}

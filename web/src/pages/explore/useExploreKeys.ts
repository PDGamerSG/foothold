import { useEffect } from "react";
import { useExplore } from "@/lib/explore-store";

/** ← → step pitches, F toggles the cut (and moves to the cut pitch), Escape clears the route. */
export function useExploreKeys(hops: number, cutPitch: number | null) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return; // leave ⌘F, ⌘← and friends to the browser
      // Leave keys to text fields, dialogs (search) and toggle groups (their own arrows). The mobile sheet is a
      // dialog that never closes, so it is not excluded: the shortcuts keep working with focus inside it.
      const skip = "input, textarea, [contenteditable], [role=dialog]:not([data-explore-sheet]), [data-slot=toggle-group]";
      if (e.target instanceof HTMLElement && e.target.closest(skip)) return;
      const s = useExplore.getState();
      if (!s.route) return;
      if (e.key === "ArrowRight") { s.step(1, hops); e.preventDefault(); }
      else if (e.key === "ArrowLeft") { s.step(-1, hops); e.preventDefault(); }
      else if (e.key.toLowerCase() === "f") { if (cutPitch !== null) s.set(s.cut ? { cut: false } : { cut: true, pitch: cutPitch }); }
      else if (e.key === "Escape") s.select(null);
    };
    // Capture phase: the mobile sheet (a Base UI drawer) stops keydown from bubbling out of it.
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [hops, cutPitch]);
}

import { ArrowLeftIcon, XIcon } from "lucide-react";
import { Link, useLocation } from "wouter";
import { rememberStop, STOPS, tourHref, useSavedStop } from "@/lib/tour";

/** After a reader opens a full page from the "Start here" tour, a small pill takes them back to the same stop. */
export function TourReturn() {
  const saved = useSavedStop();
  const [loc] = useLocation();
  if (saved === null || loc.startsWith("/tour")) return null;
  return (
    <div className="fixed right-4 bottom-4 z-40 flex items-center gap-1 rounded-full border border-line-strong bg-panel p-1 pl-1 shadow-lg shadow-black/20">
      <Link href={tourHref(saved)} className="flex items-center gap-2 rounded-full bg-rope-fill px-3 py-1.5 text-body-s font-medium text-on-rope transition-colors hover:bg-rope-fill-hover">
        <ArrowLeftIcon aria-hidden className="size-3.5" />
        Back to the tour · stop {saved + 1} of {STOPS.length}
      </Link>
      <button type="button" aria-label="Leave the tour" onClick={() => rememberStop(null)} className="grid size-7 place-items-center rounded-full text-ink-3 hover:bg-lift hover:text-snow">
        <XIcon aria-hidden className="size-3.5" />
      </button>
    </div>
  );
}

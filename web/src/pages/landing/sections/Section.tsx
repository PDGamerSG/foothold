import type { ReactNode } from "react";
import type { BEATS } from "../beats";
import { cn } from "@/lib/utils";

/**
 * One full-height beat: copy in a left column (at most 560 wide) over a left-to-right graphite scrim,
 * so it stays readable over the canvas or the poster. `beat` marks the element the scroll beat measures;
 * the route section leaves it off and marks its pitch cards instead.
 */
export function Section({ beat, id, labelledBy, className, children }: {
  beat?: (typeof BEATS)[number]; id?: string; labelledBy: string; className?: string; children: ReactNode;
}) {
  return (
    <section data-beat={beat} id={id} aria-labelledby={labelledBy} className={cn("relative flex min-h-screen items-center", className)}>
      <div aria-hidden className="pointer-events-none absolute inset-y-0 left-0 w-full bg-linear-to-r from-canvas from-30% via-canvas/85 via-60% to-transparent md:w-[800px]" />
      <div className="relative w-full px-6 py-24 md:px-20">
        <div className="max-w-[560px]">{children}</div>
      </div>
    </section>
  );
}

export function Heading({ id, children }: { id: string; children: ReactNode }) {
  return <h2 id={id} className="font-display text-display-m text-snow md:text-display-l">{children}</h2>;
}

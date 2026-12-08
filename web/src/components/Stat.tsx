import NumberFlow from "@number-flow/react";
import { cn } from "@/lib/utils";

/** A figure with what it counts under it. Numbers go through NumberFlow, so a changed value rolls instead of jumping. */
export function Stat({ value, suffix, label, className }: { value: number | string; suffix?: string; label: string; className?: string }) {
  return (
    <div className={cn("min-w-0", className)}>
      {/* Proportional figures: Mona Sans draws its tabular zero with a bar, which reads as a theta at this size. */}
      <p className="font-display text-stat whitespace-nowrap text-snow">
        {typeof value === "number" ? <NumberFlow value={value} suffix={suffix} /> : `${value}${suffix ?? ""}`}
      </p>
      <p className="mt-2 text-body-s text-ink-3">{label}</p>
    </div>
  );
}

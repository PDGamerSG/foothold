import NumberFlow from "@number-flow/react";
import { cn } from "@/lib/utils";

/** A big figure with a label under it. Numbers go through NumberFlow, so a changed value rolls instead of jumping. */
export function Stat({ value, suffix, label, className }: { value: number | string; suffix?: string; label: string; className?: string }) {
  return (
    <div className={cn("min-w-0", className)}>
      <p className="text-stat font-light whitespace-nowrap text-snow tabular-nums">
        {typeof value === "number" ? <NumberFlow value={value} suffix={suffix} /> : `${value}${suffix ?? ""}`}
      </p>
      <p className="label mt-2 text-ink-3">{label}</p>
    </div>
  );
}

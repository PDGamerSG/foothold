import { useEffect, useState } from "react";

/**
 * Elapsed time while something slow runs (a repository scan, a cold query server), with an honest range instead of
 * a fake progress bar.
 */
export function WaitStatus({ label, min = 2, max = 15, onCancel }: { label: string; min?: number; max?: number; onCancel?: () => void }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const start = Date.now();
    const t = setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-raised px-4 py-3" role="status">
      <div className="space-y-0.5 text-body-s">
        <p className="font-semibold text-snow">{label}</p>
        <p className="text-ink-2">
          {elapsed > max ? "Taking longer than usual. The server may be waking up; keep waiting or try again." : `Usually ${min}–${max} seconds.`}
        </p>
        <p className="label text-ink-3 tabular-nums" aria-live="off">{elapsed}s elapsed</p>
      </div>
      {onCancel && (
        <button type="button" onClick={onCancel} className="rounded-md border border-line px-3 py-1.5 text-body-s text-ink-2 hover:bg-lift hover:text-snow">
          Cancel
        </button>
      )}
    </div>
  );
}

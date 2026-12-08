export function Kicker({ n, label }: { n?: string; label: string }) {
  return (
    <p className="label flex items-center gap-3">
      {n && <span className="text-rope">{n}</span>}
      <span aria-hidden className="h-px w-8 bg-line-strong" />
      <span className="text-ink-3">{label}</span>
    </p>
  );
}

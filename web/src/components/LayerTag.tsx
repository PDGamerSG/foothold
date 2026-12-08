export function LayerTag({ level, layer, count }: { level: string; layer: string; count: number }) {
  return (
    <span className="label inline-flex items-center gap-2 text-ink-4">
      <span aria-hidden className="h-px w-4 bg-ink-3" />{level}<span className="text-ink-2">{layer}</span>{count}
    </span>
  );
}

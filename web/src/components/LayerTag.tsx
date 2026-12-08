import { layerName } from "@/lib/words";

/** A ledge's name beside its rim in the scene: a short leader line, the level, the name and how many holds it carries. */
export function LayerTag({ level, layer, count }: { level: string; layer: string; count: number }) {
  return (
    <span className="label inline-flex items-center gap-2 text-ink-3">
      <span aria-hidden className="h-px w-4 bg-ink-4" />
      <span>{level}</span>
      <span className="text-ink-2">{layerName(layer)}</span>
      <span>{count}</span>
    </span>
  );
}

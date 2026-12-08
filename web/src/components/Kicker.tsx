/** What page or part of the product you are in, above a page title. Sentence case, quiet, no ornament. */
export function Kicker({ label }: { label: string }) {
  return <p className="text-body-s font-medium text-ink-3">{label}</p>;
}

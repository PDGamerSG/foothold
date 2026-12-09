/** The opening paragraph, on the page and at the top of the Markdown file. */
export const INTRO =
  "A briefing is the one page to read before anything else. It is for a new engineer on their first day, or a judge " +
  "with five minutes: where an attacker could start, what they could reach, and what to do first. Every number " +
  "below is counted live from the graph. Download it as a Markdown file to share or keep.";

/** The words this briefing uses, defined once, before they appear. */
export function Terms({ terms }: { terms: [string, string][] }) {
  return (
    <section aria-labelledby="b-terms" className="rounded-lg border border-line px-4 py-3">
      <h2 id="b-terms" className="label mb-2 text-ink-3">Words used here</h2>
      <dl className="grid gap-x-8 gap-y-2 md:grid-cols-2">
        {terms.map(([t, d]) => (
          <div key={t} className="min-w-0 text-body-s">
            <dt className="inline font-semibold text-snow">{t}: </dt>
            <dd className="inline text-ink-2">{d}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

import { api } from "../api/endpoints";
import CoverageSummary from "../components/CoverageSummary";
import { Card, ErrorState, Loading, PageHeader } from "../components/ui";
import { useApi } from "../lib/useApi";

export default function CoveragePage() {
  const coverage = useApi("coverage", (signal) => api.coverage(signal));
  return (
    <div className="space-y-6">
      <PageHeader
        title="Coverage & About"
        subtitle="What the statistics are based on, and what they cannot tell you."
        crumbs={[{ label: "Home", to: "/" }, { label: "Coverage & About" }]}
      />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Imported data">
          {coverage.status === "loading" && <Loading label="Loading coverage" />}
          {coverage.status === "error" && (
            <ErrorState error={coverage.error} onRetry={coverage.retry} />
          )}
          {coverage.data && <CoverageSummary coverage={coverage.data.coverage} />}
        </Card>
        <Card title="Supported formats">
          <dl className="space-y-2 text-sm text-slate-700">
            <div>
              <dt className="font-medium text-slate-900">Test</dt>
              <dd>
                Men&apos;s Test matches (up to two innings per side; no limited-overs phases).
              </dd>
            </div>
            <div>
              <dt className="font-medium text-slate-900">ODI</dt>
              <dd>Men&apos;s One Day Internationals (50 overs; phases 1–10, 11–40, 41–50).</dd>
            </div>
            <div>
              <dt className="font-medium text-slate-900">T20I</dt>
              <dd>
                Men&apos;s official Twenty20 Internationals (20 overs; phases 1–6, 7–15, 16–20).
                Domestic and non-official T20 matches are excluded.
              </dd>
            </div>
            <div>
              <dt className="font-medium text-slate-900">IPL</dt>
              <dd>
                The men&apos;s Indian Premier League, every season from 2008 (20 overs; phases 1–6,
                7–15, 16–20). It is the only franchise competition included and is shown as its own
                format. Seasons are named by the year they were played (Cricsheet labels the 2008,
                2010 and 2020 seasons &quot;2007/08&quot;, &quot;2009/10&quot; and
                &quot;2020/21&quot;). Franchise names are shown as recorded, so renamed franchises
                appear separately: Delhi Daredevils / Delhi Capitals, Kings XI Punjab / Punjab
                Kings, Royal Challengers Bangalore / Royal Challengers Bengaluru, and Rising Pune
                Supergiants / Rising Pune Supergiant. Impact Player substitutes (from 2023) are
                credited with the match, as is the player they replaced.
              </dd>
            </div>
          </dl>
          <p className="mt-3 text-sm text-slate-600">
            Formats are never mixed. A combined total, when explicitly chosen, covers the three
            international formats only; IPL statistics are always separate.
          </p>
        </Card>
      </div>

      <Card title="Limitations">
        {coverage.data ? (
          <ul className="list-disc space-y-2 pl-5 text-sm text-slate-700">
            {coverage.data.coverage.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        ) : coverage.status === "loading" ? (
          <Loading label="Loading limitations" />
        ) : null}
      </Card>

      <Card title="“Not available” is not zero">
        <div className="space-y-2 text-sm text-slate-700">
          <p>
            A dash (<strong>—</strong>) means the value cannot be determined from the data — for
            example a batting average for a player who was never dismissed, a strike rate with no
            balls faced, or a city the source did not record.
          </p>
          <p>
            A <strong>0</strong> means it genuinely did not happen in the covered matches — for
            example no sixes in innings that were played and recorded.
          </p>
        </div>
      </Card>

      <Card title="Data source and licence">
        <p className="text-sm text-slate-700">
          {coverage.data?.source.attribution ??
            "Ball-by-ball data from Cricsheet (https://cricsheet.org), licensed under the Open Data Commons Attribution License 1.0."}
        </p>
        <p className="mt-2 text-sm text-slate-700">
          International and Indian Premier League data both come from Cricsheet&apos;s official
          downloads under the same licence. &quot;Indian Premier League&quot;, &quot;IPL&quot; and
          the franchise names are trademarks of their owners; they are used here only to describe
          the data. This site is not affiliated with or endorsed by the BCCI, the IPL or any
          franchise, and uses no team logos.
        </p>
        <p className="mt-2 text-sm">
          <a
            className="font-medium text-pitch-800 underline"
            href={coverage.data?.source.url ?? "https://cricsheet.org"}
            target="_blank"
            rel="noreferrer"
          >
            {coverage.data?.source.name ?? "Cricsheet"}
          </a>{" "}
          ·{" "}
          <a
            className="font-medium text-pitch-800 underline"
            href={
              coverage.data?.source.licence_url ?? "http://opendatacommons.org/licenses/by/1.0/"
            }
            target="_blank"
            rel="noreferrer"
          >
            {coverage.data?.source.licence ?? "Open Data Commons Attribution License 1.0 (ODC-BY)"}
          </a>
        </p>
      </Card>

      <Card title="Player photos">
        <div className="space-y-2 text-sm text-slate-700">
          <p>
            Photos come from{" "}
            <a
              className="font-medium text-pitch-800 underline"
              href="https://commons.wikimedia.org"
              target="_blank"
              rel="noreferrer"
            >
              Wikimedia Commons
            </a>{" "}
            and are used under their free licences (Creative Commons, public domain or the
            Government Open Data Licence – India). Each photo&apos;s author and licence are credited
            on the player&apos;s profile and on comparison cards.
          </p>
          <p>
            A photo is shown only when the player&apos;s ESPNcricinfo ID from the Cricsheet register
            matches exactly one person on{" "}
            <a
              className="font-medium text-pitch-800 underline"
              href="https://www.wikidata.org"
              target="_blank"
              rel="noreferrer"
            >
              Wikidata
            </a>{" "}
            whose listed image is freely licensed. Photos are never matched by name alone; players
            without a verified photo are shown with their initials.
          </p>
        </div>
      </Card>
    </div>
  );
}

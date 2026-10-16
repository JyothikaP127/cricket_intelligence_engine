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
                Domestic, franchise and non-official T20 matches are excluded.
              </dd>
            </div>
          </dl>
          <p className="mt-3 text-sm text-slate-600">
            Formats are never mixed unless a combined total is explicitly chosen.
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
    </div>
  );
}

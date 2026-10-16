import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { api } from "../api/endpoints";
import CoverageSummary from "../components/CoverageSummary";
import { Card, ErrorState, Loading, Notice, buttonClass, inputClass } from "../components/ui";
import { useApi } from "../lib/useApi";

export default function HomePage() {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const coverage = useApi("coverage", (signal) => api.coverage(signal));
  const tooShort = q.trim().length > 0 && q.trim().length < 2;

  return (
    <div className="space-y-8">
      <section className="rounded-2xl bg-gradient-to-br from-pitch-800 to-pitch-700 px-6 py-10 text-white shadow sm:px-10">
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">Cricket Intelligence</h1>
        <p className="mt-2 max-w-2xl text-pitch-50">
          Player statistics, comparisons and scorecards for men&apos;s international Test, ODI and
          T20I cricket, calculated from Cricsheet ball-by-ball data.
        </p>
        <form
          role="search"
          className="mt-6 flex max-w-xl flex-col gap-2 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault();
            if (q.trim().length >= 2) navigate(`/players?q=${encodeURIComponent(q.trim())}`);
          }}
        >
          <label htmlFor="home-search" className="sr-only">
            Search players by name or alias
          </label>
          <input
            id="home-search"
            type="search"
            className={`${inputClass} flex-1`}
            placeholder="Search players, e.g. Virat Kohli"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-describedby="home-search-hint"
          />
          <button
            type="submit"
            className={`${buttonClass} bg-leather-600 hover:bg-leather-700`}
            disabled={q.trim().length < 2}
          >
            Search
          </button>
        </form>
        <p id="home-search-hint" className="mt-2 text-sm text-pitch-50">
          {tooShort ? "Type at least 2 characters." : "Names, aliases or Cricinfo IDs work."}
        </p>
      </section>

      <div className="grid gap-4 md:grid-cols-3">
        <Link
          to="/players"
          className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm hover:border-pitch-600"
        >
          <h2 className="font-semibold text-slate-900">Players</h2>
          <p className="mt-1 text-sm text-slate-600">
            Profiles, batting, bowling and fielding by format, form and splits.
          </p>
        </Link>
        <Link
          to="/compare"
          className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm hover:border-pitch-600"
        >
          <h2 className="font-semibold text-slate-900">Compare players</h2>
          <p className="mt-1 text-sm text-slate-600">
            Two players side by side under the same format and filters.
          </p>
        </Link>
        <Link
          to="/matches"
          className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm hover:border-pitch-600"
        >
          <h2 className="font-semibold text-slate-900">Matches</h2>
          <p className="mt-1 text-sm text-slate-600">Search matches and open full scorecards.</p>
        </Link>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Dataset coverage">
          {coverage.status === "loading" && <Loading label="Loading coverage" />}
          {coverage.status === "error" && (
            <ErrorState error={coverage.error} onRetry={coverage.retry} />
          )}
          {coverage.data && (
            <>
              <CoverageSummary coverage={coverage.data.coverage} />
              <p className="mt-3 text-sm">
                <Link to="/coverage" className="font-medium text-pitch-800 underline">
                  Coverage details and limitations
                </Link>
              </p>
            </>
          )}
        </Card>
        <Card title="About the statistics">
          <ul className="list-disc space-y-2 pl-5 text-sm text-slate-700">
            <li>
              Supported formats: men&apos;s international Test, ODI and T20I, always kept separate.
            </li>
            <li>
              Every number is calculated from imported ball-by-ball records; nothing is estimated.
            </li>
            <li>
              “—” means a value is not available (for example an average with no dismissals); it is
              never shown as 0.
            </li>
          </ul>
          <div className="mt-4">
            <Notice tone="warning" title="Not complete career records">
              Statistics cover only the matches imported from Cricsheet; the date ranges actually
              available for each format are shown in the coverage table. Cricsheet has no
              ball-by-ball data for older matches, some later matches are missing, and matches
              involving Afghanistan are currently withheld.
            </Notice>
          </div>
          <p className="mt-4 text-sm text-slate-600">
            Data:{" "}
            <a
              className="font-medium text-pitch-800 underline"
              href="https://cricsheet.org"
              target="_blank"
              rel="noreferrer"
            >
              Cricsheet
            </a>{" "}
            (
            <a
              className="underline"
              href="http://opendatacommons.org/licenses/by/1.0/"
              target="_blank"
              rel="noreferrer"
            >
              ODC-BY 1.0
            </a>
            ).
          </p>
        </Card>
      </div>
    </div>
  );
}

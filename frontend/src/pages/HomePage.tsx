import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { api } from "../api/endpoints";
import CoverageSummary from "../components/CoverageSummary";
import { Card, ErrorState, FormatChip, Loading, Notice } from "../components/ui";
import { useApi } from "../lib/useApi";

/** Decorative stumps and ball for the hero (hidden from assistive technology). */
function HeroArt() {
  return (
    <svg
      viewBox="0 0 220 220"
      aria-hidden="true"
      className="pointer-events-none absolute -right-6 -bottom-6 hidden h-64 w-64 opacity-95 md:block lg:h-80 lg:w-80"
    >
      <defs>
        <radialGradient id="hero-ball" cx="35%" cy="30%" r="75%">
          <stop offset="0%" stopColor="#ff7b7b" />
          <stop offset="55%" stopColor="#c81e2c" />
          <stop offset="100%" stopColor="#6f0d15" />
        </radialGradient>
        <linearGradient id="hero-wood" x1="0" x2="1">
          <stop offset="0%" stopColor="#fde68a" />
          <stop offset="100%" stopColor="#f59e0b" />
        </linearGradient>
      </defs>
      <circle cx="120" cy="120" r="92" fill="#ffffff" opacity="0.08" />
      <circle cx="120" cy="120" r="62" fill="#ffffff" opacity="0.08" />
      {[86, 112, 138].map((x) => (
        <rect key={x} x={x} y="58" width="12" height="130" rx="6" fill="url(#hero-wood)" />
      ))}
      <rect x="82" y="50" width="34" height="8" rx="4" fill="#fff4d6" />
      <rect x="120" y="50" width="34" height="8" rx="4" fill="#fff4d6" />
      <circle cx="58" cy="150" r="26" fill="url(#hero-ball)" />
      <path
        d="M44 131c7 8 7 30 0 38M72 131c-7 8-7 30 0 38"
        fill="none"
        stroke="#fff4d6"
        strokeWidth="2.2"
        strokeDasharray="3 2.4"
        strokeLinecap="round"
      />
    </svg>
  );
}

const FEATURES = [
  {
    to: "/players",
    title: "Players",
    body: "Profiles with photos, batting, bowling and fielding by format, form, splits and similar players.",
    icon: "🏏",
    tint: "from-sky-50 to-white ring-sky-200 hover:ring-sky-400",
    bubble: "bg-sky-100",
  },
  {
    to: "/compare",
    title: "Compare players",
    body: "Two players side by side under the same format and filters, plus batter v bowler matchups.",
    icon: "⚖️",
    tint: "from-sun-50 to-white ring-sun-200 hover:ring-sun-400",
    bubble: "bg-sun-100",
  },
  {
    to: "/matches",
    title: "Matches",
    body: "Search Test, ODI, T20I and IPL matches and open full ball-by-ball scorecards.",
    icon: "🏟️",
    tint: "from-ball-50 to-white ring-ball-200 hover:ring-ball-500",
    bubble: "bg-ball-100",
  },
];

export default function HomePage() {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const coverage = useApi("coverage", (signal) => api.coverage(signal));
  const tooShort = q.trim().length > 0 && q.trim().length < 2;

  return (
    <div className="space-y-10">
      <section
        className="relative overflow-hidden rounded-[2rem] bg-pitch-800 px-6 py-10 text-white shadow-xl shadow-pitch-900/25 sm:px-10 sm:py-14"
        style={{
          backgroundImage:
            "repeating-linear-gradient(90deg, rgba(255,255,255,0.05) 0 48px, transparent 48px 96px), radial-gradient(circle at 15% 0%, #1fa463 0%, transparent 55%), linear-gradient(135deg, #14532d 0%, #166534 45%, #0f5132 100%)",
        }}
      >
        <HeroArt />
        <div className="relative max-w-2xl">
          <p className="inline-flex flex-wrap items-center gap-2 rounded-full bg-white/10 px-3 py-1.5 text-sm font-semibold ring-1 ring-white/20">
            <span>Men&apos;s cricket</span>
            <FormatChip format="test" />
            <FormatChip format="odi" />
            <FormatChip format="t20i" />
            <FormatChip format="ipl" />
          </p>
          <h1 className="mt-5 text-4xl leading-tight font-extrabold tracking-tight text-balance sm:text-5xl">
            Cricket, across every{" "}
            <span className="block bg-gradient-to-r from-sun-200 to-sun-400 bg-clip-text text-transparent">
              match, player &amp; format.
            </span>
          </h1>
          <p className="mt-4 max-w-xl text-lg text-pitch-50">
            Player statistics, comparisons and scorecards for international Test, ODI and T20I
            cricket and the Indian Premier League, calculated from Cricsheet ball-by-ball data.
          </p>
          <form
            role="search"
            className="mt-7 flex max-w-xl flex-col gap-2 rounded-3xl bg-white p-2 shadow-lg sm:flex-row sm:rounded-full"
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
              className="w-full flex-1 rounded-full border-0 bg-transparent px-4 py-2.5 text-slate-900 placeholder:text-slate-500"
              placeholder="Search players, e.g. Virat Kohli"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              aria-describedby="home-search-hint"
            />
            <button
              type="submit"
              className="inline-flex items-center justify-center rounded-full bg-gradient-to-r from-ball-600 to-ball-700 px-6 py-2.5 font-semibold text-white shadow-md transition hover:from-ball-700 hover:to-ball-800 disabled:cursor-not-allowed disabled:opacity-60"
              disabled={q.trim().length < 2}
            >
              Search
            </button>
          </form>
          <p id="home-search-hint" className="mt-3 text-sm text-pitch-50">
            {tooShort ? "Type at least 2 characters." : "Names, aliases or Cricinfo IDs work."}
          </p>
        </div>
      </section>

      <div className="grid gap-4 md:grid-cols-3">
        {FEATURES.map((f) => (
          <Link
            key={f.to}
            to={f.to}
            className={`lift group rounded-2xl bg-gradient-to-br p-6 shadow-sm ring-1 ${f.tint}`}
          >
            <span
              aria-hidden="true"
              className={`inline-flex h-12 w-12 items-center justify-center rounded-2xl text-2xl ${f.bubble}`}
            >
              {f.icon}
            </span>
            <h2 className="mt-4 text-xl font-bold text-pitch-950">
              {f.title}{" "}
              <span
                aria-hidden="true"
                className="inline-block transition group-hover:translate-x-1"
              >
                →
              </span>
            </h2>
            <p className="mt-1 text-sm text-slate-700">{f.body}</p>
          </Link>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Dataset coverage">
          {coverage.status === "loading" && <Loading label="Loading coverage" />}
          {coverage.status === "error" && (
            <ErrorState error={coverage.error} onRetry={coverage.retry} />
          )}
          {coverage.data && (
            <>
              <CoverageSummary coverage={coverage.data.coverage} />
              <p className="mt-3 text-sm">
                <Link to="/coverage" className="font-semibold text-pitch-800 underline">
                  Coverage details and limitations
                </Link>
              </p>
            </>
          )}
        </Card>
        <Card title="About the statistics">
          <ul className="space-y-3 text-sm text-slate-700">
            {[
              "Supported formats: men's international Test, ODI and T20I, and the Indian Premier League (IPL), always kept separate. IPL is never added to international totals.",
              "Every number is calculated from imported ball-by-ball records; nothing is estimated.",
              "“—” means a value is not available (for example an average with no dismissals); it is never shown as 0.",
            ].map((item, i) => (
              <li key={i} className="flex gap-3">
                <span
                  aria-hidden="true"
                  className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full bg-gradient-to-br from-pitch-400 to-pitch-700"
                />
                <span>{item}</span>
              </li>
            ))}
          </ul>
          <div className="mt-5">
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
              className="font-semibold text-pitch-800 underline"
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
            ). Player photos: Wikimedia Commons (free licences, credited on each profile).
          </p>
        </Card>
      </div>
    </div>
  );
}

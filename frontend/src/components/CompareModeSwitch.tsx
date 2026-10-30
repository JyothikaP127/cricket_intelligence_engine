import { Link } from "react-router";

export type CompareMode = "players" | "matchup";

/** The Compare page's two modes. The mode is part of the URL (`?mode=matchup`), so links work. */
export function readCompareMode(params: URLSearchParams): CompareMode {
  return params.get("mode") === "matchup" ? "matchup" : "players";
}

const MODES: { mode: CompareMode; label: string; to: string }[] = [
  { mode: "players", label: "Player vs Player", to: "/compare" },
  { mode: "matchup", label: "Batter vs Bowler", to: "/compare?mode=matchup" },
];

export default function CompareModeSwitch({ mode }: { mode: CompareMode }) {
  return (
    <nav aria-label="Comparison mode" className="mb-6">
      <ul className="flex w-full gap-1 rounded-full bg-white p-1 shadow-sm ring-1 ring-slate-200 sm:inline-flex sm:w-auto">
        {MODES.map((m) => {
          const active = m.mode === mode;
          return (
            <li key={m.mode} className="flex-1 sm:flex-none">
              <Link
                to={m.to}
                aria-current={active ? "page" : undefined}
                className={`block rounded-full px-4 py-2 text-center text-sm font-semibold transition sm:px-5 ${
                  active
                    ? "bg-gradient-to-r from-pitch-700 to-pitch-800 text-white shadow-md shadow-pitch-900/20"
                    : "text-pitch-900 hover:bg-pitch-50"
                }`}
              >
                {m.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

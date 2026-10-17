import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import type { ComparisonSide, MatchPerformance } from "../api/endpoints";
import { date } from "../lib/format";

const PITCH = "#15803d";
const PITCH_LIGHT = "#7ddba6";
const BALL = "#c81e2c";
const SKY = "#0284c7";
const GRID = "#e7e1d3";
const TOP_RADIUS: [number, number, number, number] = [6, 6, 0, 0];

function ChartFigure({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: React.ReactNode;
}) {
  return (
    <figure className="w-full" aria-label={`${title}. ${description}`}>
      <figcaption className="mb-2">
        <span className="font-medium text-slate-900">{title}</span>
        <span className="block text-xs text-slate-600">{description}</span>
      </figcaption>
      <div className="h-64 w-full" aria-hidden="true">
        {children}
      </div>
    </figure>
  );
}

/** One bar per batting innings (oldest first). Matches where the player did not bat have no bar. */
export function BattingFormChart({ items }: { items: MatchPerformance[] }) {
  const data = items.flatMap((m) =>
    m.batting.map((b) => ({
      label: `${date(m.start_date)}${m.batting.length > 1 ? ` (${b.innings_number})` : ""}`,
      opponent: m.opponent.name,
      runs: b.runs,
      notOut: b.not_out,
    })),
  );
  if (data.length === 0) return null;
  return (
    <ChartFigure
      title="Runs per innings"
      description="Oldest first. Lighter bars are not-out innings. Matches where the player did not bat are omitted. The same values are listed in the table."
    >
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID} />
          <XAxis dataKey="label" tick={{ fontSize: 11 }} interval="preserveStartEnd" />
          <YAxis allowDecimals={false} width={36} />
          <Tooltip
            formatter={(value, _name, item) => [
              `${value}${(item.payload as { notOut: boolean }).notOut ? "*" : ""}`,
              `v ${(item.payload as { opponent: string }).opponent}`,
            ]}
          />
          <Bar dataKey="runs" name="Runs" radius={TOP_RADIUS}>
            {data.map((d, i) => (
              <Cell key={i} fill={d.notOut ? PITCH_LIGHT : PITCH} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </ChartFigure>
  );
}

export function BowlingFormChart({ items }: { items: MatchPerformance[] }) {
  const data = items.flatMap((m) =>
    m.bowling.map((b) => ({
      label: `${date(m.start_date)}${m.bowling.length > 1 ? ` (${b.innings_number})` : ""}`,
      wickets: b.wickets,
      runs: b.runs_conceded,
      opponent: m.opponent.name,
    })),
  );
  if (data.length === 0) return null;
  return (
    <ChartFigure
      title="Wickets per bowling innings"
      description="Oldest first. Matches where the player did not bowl are omitted. The same values are listed in the table."
    >
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID} />
          <XAxis dataKey="label" tick={{ fontSize: 11 }} interval="preserveStartEnd" />
          <YAxis allowDecimals={false} width={28} />
          <Tooltip
            formatter={(value, _name, item) => [
              `${value}/${(item.payload as { runs: number }).runs}`,
              `v ${(item.payload as { opponent: string }).opponent}`,
            ]}
          />
          <Bar dataKey="wickets" name="Wickets" fill={BALL} radius={TOP_RADIUS} />
        </BarChart>
      </ResponsiveContainer>
    </ChartFigure>
  );
}

export interface CompareMetric {
  label: string;
  values: [number | null, number | null];
}

/** Grouped bars for metrics on the same scale. A null value is drawn as a gap, never as zero. */
export function ComparisonChart({
  title,
  description,
  sides,
  metrics,
}: {
  title: string;
  description: string;
  sides: ComparisonSide[];
  metrics: CompareMetric[];
}) {
  const names = sides.map((s) => s.player.name);
  const data = metrics.map((m) => ({ label: m.label, a: m.values[0], b: m.values[1] }));
  return (
    <ChartFigure title={title} description={description}>
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID} />
          <XAxis dataKey="label" tick={{ fontSize: 12 }} />
          <YAxis width={40} />
          <Tooltip
            formatter={(value) => (value === null ? "Not available" : Number(value).toFixed(2))}
          />
          <Legend />
          <Bar dataKey="a" name={names[0]} fill={PITCH} radius={TOP_RADIUS} />
          <Bar dataKey="b" name={names[1]} fill={SKY} radius={TOP_RADIUS} />
        </BarChart>
      </ResponsiveContainer>
    </ChartFigure>
  );
}

export function SplitChart({
  title,
  description,
  data,
}: {
  title: string;
  description: string;
  data: { label: string; value: number }[];
}) {
  if (data.length === 0) return null;
  return (
    <ChartFigure title={title} description={description}>
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={GRID} />
          <XAxis
            dataKey="label"
            tick={{ fontSize: 11 }}
            interval={0}
            angle={data.length > 6 ? -25 : 0}
            textAnchor={data.length > 6 ? "end" : "middle"}
            height={data.length > 6 ? 60 : 30}
          />
          <YAxis allowDecimals={false} width={40} />
          <Tooltip />
          <Bar dataKey="value" name="Runs" fill={PITCH} radius={TOP_RADIUS} />
        </BarChart>
      </ResponsiveContainer>
    </ChartFigure>
  );
}

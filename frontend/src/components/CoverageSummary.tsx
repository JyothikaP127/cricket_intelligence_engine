import type { CoverageResponse } from "../api/endpoints";
import { date, dateRange, formatLabel, int } from "../lib/format";

/** Imported matches per format, exactly as reported by GET /api/v1/coverage. */
export default function CoverageSummary({ coverage }: { coverage: CoverageResponse["coverage"] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Imported matches per format</caption>
        <thead className="border-b border-slate-200 text-left">
          <tr>
            <th scope="col" className="py-2 pr-4 font-semibold">
              Format
            </th>
            <th scope="col" className="py-2 pr-4 text-right font-semibold">
              Matches
            </th>
            <th scope="col" className="py-2 font-semibold">
              Earliest – latest match available
            </th>
          </tr>
        </thead>
        <tbody>
          {coverage.dataset.map((row) => (
            <tr key={row.format} className="border-b border-slate-100">
              <th scope="row" className="py-2 pr-4 text-left font-medium">
                {formatLabel(row.format)}
              </th>
              <td className="py-2 pr-4 text-right">{int(row.matches)}</td>
              <td className="py-2">{dateRange(row.first_match_date, row.last_match_date)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {coverage.requested_from && (
        <p className="mt-2 text-xs text-slate-600">
          Import target: matches from {date(coverage.requested_from)} onward. Where an international
          format starts later, Cricsheet has no earlier data for it; the IPL began in 2008.
        </p>
      )}
    </div>
  );
}

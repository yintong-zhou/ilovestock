import { VerdictBadge } from './components'
import { when } from './format'
import { savedStrategyLabel } from './strategy'
import type { ArchivedAnalysis, HistoryRow } from './types'

export default function AnalysisSummaryTable({ rows, showTicker = true }: {
  rows: (HistoryRow | ArchivedAnalysis)[]
  showTicker?: boolean
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-muted">
          <tr className="border-b border-line">
            {showTicker && <th scope="col" className="py-2 pr-4 font-normal">Ticker</th>}
            <th scope="col" className="py-2 pr-4 font-normal">Strategy</th>
            <th scope="col" className="py-2 pr-4 font-normal">Result</th>
            <th scope="col" className="py-2 font-normal">Analyzed</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="border-b border-line/60 last:border-0">
              {showTicker && (
                <th scope="row" className="py-3 pr-4">
                  <a href={`#history/${encodeURIComponent(row.ticker)}`} className="font-semibold text-teal-tint hover:underline">
                    {row.ticker}
                  </a>
                </th>
              )}
              <td className="py-3 pr-4 font-semibold">{savedStrategyLabel(row.profile)}</td>
              <td className="py-3 pr-4">
                {row.profile === 'current' ? <VerdictBadge verdict={row.verdict} /> : row.outcome}
              </td>
              <td className="py-3 whitespace-nowrap text-muted"><time dateTime={row.analyzed_at}>{when(row.analyzed_at)}</time></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

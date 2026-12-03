import { useTranslation } from 'react-i18next'

import { ColumnCaption, TableViewport, VerdictBadge } from './components'
import { when } from './format'
import { savedStrategyLabel } from './strategy'
import type { ArchivedAnalysis, HistoryRow } from './types'

export default function AnalysisSummaryTable({ rows, showTicker = true }: {
  rows: (HistoryRow | ArchivedAnalysis)[]
  showTicker?: boolean
}) {
  const { t } = useTranslation()
  return (
    <TableViewport label={t('ui.summaries')}>
      <table role="table" className="reflow-table w-full text-left text-sm">
        <thead role="rowgroup" className="text-muted">
          <tr role="row" className="border-b border-line">
            {showTicker && <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('common.ticker')}</th>}
            <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('ui.strategy')}</th>
            <th role="columnheader" scope="col" className="py-2 pr-4 font-normal">{t('ui.result')}</th>
            <th role="columnheader" scope="col" className="py-2 font-normal">{t('ui.analyzed')}</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          {rows.map((row) => (
            <tr key={row.id} role="row" className="border-b border-line/60 last:border-0">
              {showTicker && (
                <th role="rowheader" scope="row" className="py-3 pr-4">
                  <a href={`#history/${encodeURIComponent(row.ticker)}`} className="font-semibold text-teal-tint hover:underline">
                    {row.ticker}
                  </a>
                </th>
              )}
              <td role="cell" className="py-3 pr-4 font-semibold">{savedStrategyLabel(row.profile)}</td>
              <td role="cell" className="py-3 pr-4">
                <ColumnCaption>{t('ui.result')}</ColumnCaption>
                {row.profile === 'current' ? <VerdictBadge verdict={row.verdict} /> : row.outcome}
              </td>
              <td role="cell" data-full={!showTicker || undefined} className="py-3 whitespace-nowrap text-muted">
                <ColumnCaption>{t('ui.analyzed')}</ColumnCaption><time dateTime={row.analyzed_at}>{when(row.analyzed_at)}</time>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableViewport>
  )
}

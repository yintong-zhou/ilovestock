import { useEffect, useState } from 'react'

import AnalysisSummaryTable from '../AnalysisSummaryTable'
import { api } from '../api'
import { Message, PageHeader, Panel } from '../components'
import { latestByTicker } from '../format'
import type { ArchivedAnalysis, HistoryRow } from '../types'

export default function Portfolio({ onApiError }: { onApiError: (e: unknown) => void }) {
  const [rows, setRows] = useState<(HistoryRow | ArchivedAnalysis)[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([api.history(), api.archivedAnalyses()]).then(
      ([history, archive]) => setRows(latestByTicker([...history, ...archive])),
      (e: Error) => {
        setError(e.message)
        onApiError(e)
      },
    )
  }, [onApiError])

  return (
    <>
      <PageHeader title="Portfolio">Latest saved analysis per ticker.</PageHeader>
      {error && <Message kind="error">{error}</Message>}
      {!rows && !error && <p role="status" className="text-muted">Loading saved analyses…</p>}
      {rows && (
        <Panel>
          {rows.length ? <AnalysisSummaryTable rows={rows} /> : (
            <p className="text-muted">No saved analyses. <a href="#analysis" className="text-teal-tint hover:underline">Analyze a ticker</a></p>
          )}
        </Panel>
      )}
    </>
  )
}

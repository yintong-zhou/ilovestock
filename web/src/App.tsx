import { useCallback, useEffect, useState } from 'react'
import { Trans, useTranslation } from 'react-i18next'

import { api, ApiError } from './api'
import { Button, Message } from './components'
import Analysis from './pages/Analysis'
import Dashboard from './pages/Dashboard'
import History from './pages/History'
import Logs from './pages/Logs'
import Portfolio from './pages/Portfolio'
import Screener from './pages/Screener'
import Settings from './pages/Settings'
import Watchlist from './pages/Watchlist'
import PinScreen from './PinScreen'
import Sidebar from './Sidebar'
import { parseHash } from './strategy'
import type { AnalyzeOut, PinStatus, ScreenOut, Strategies } from './types'
import { useRun } from './useRun'

export default function App() {
  const { t } = useTranslation()
  const [status, setStatus] = useState<PinStatus | null>(null)
  const [error, setError] = useState('')
  const [{ page, arg, profile, methods }, setRoute] = useState(() => parseHash(window.location.hash))
  const [strategies, setStrategies] = useState<Strategies | null>(null)
  const [strategyError, setStrategyError] = useState('')
  const [settingsRevision, setSettingsRevision] = useState(0)

  const refresh = useCallback(() => {
    api.pinStatus().then((nextStatus) => {
      setStatus(nextStatus)
      setError('')
    }, (e: Error) => setError(e.message))
  }, [])

  useEffect(refresh, [refresh])

  useEffect(() => {
    const onHash = () => {
      setRoute(parseHash(window.location.hash))
      window.scrollTo(0, 0) // each page opens at its top
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  // Any 401 from a page means the session ended (server restart, PIN changed elsewhere).
  const onApiError = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) refresh()
    },
    [refresh],
  )
  // Keep the runs and their Stop controls available when navigating between pages.
  const analysisRun = useRun<AnalyzeOut>(onApiError)
  const screenRun = useRun<ScreenOut>(onApiError)

  const unlocked = status?.unlocked
  useEffect(() => {
    if (!unlocked) return
    let active = true
    api.strategies().then(
      (settings) => {
        if (!active) return
        setStrategies(settings)
        setStrategyError('')
      },
      (e: Error) => {
        if (!active) return
        setStrategyError(e.message)
        onApiError(e)
      },
    )
    return () => { active = false }
  }, [unlocked, settingsRevision, onApiError])

  if (error) {
    return (
      <main className="grid min-h-dvh place-items-center p-4">
        <section className="w-full max-w-md rounded-md border border-line bg-panel p-6 sm:p-8">
          <h1 className="font-heading text-2xl font-bold">{t('ui.serverDown')}</h1>
          <p className="mt-3 text-muted"><Trans i18nKey="ui.serverHint" components={{ code: <code className="text-text" /> }} /></p>
          <Message kind="error">{error}</Message>
          <Button className="mt-6" onClick={refresh}>{t('ui.retry')}</Button>
        </section>
      </main>
    )
  }
  if (!status) return null
  if (!status.configured) return <PinScreen mode="setup" onUnlocked={refresh} />
  if (!status.unlocked) return <PinScreen mode="unlock" onUnlocked={refresh} />

  async function lock() {
    await api.lock()
    analysisRun.reset()
    screenRun.reset()
    setStrategies(null)
    setStrategyError('')
    refresh()
  }

  return (
    <>
      <Sidebar page={page} onLock={lock} />
      <main className="min-w-0 px-4 py-5 sm:px-6 sm:py-6 lg:ml-60 xl:px-8 xl:py-8 2xl:px-12">
        <div className="@container/workspace mx-auto min-w-0 max-w-[1440px]">
        {strategyError && (page === 'analysis' || page === 'screener') && (
          <Message kind="error">Could not load strategy settings. {strategyError}</Message>
        )}
        {page === 'dashboard' && <Dashboard onApiError={onApiError} />}
        {page === 'portfolio' && <Portfolio key={arg} initialTicker={arg} onApiError={onApiError} />}
        {page === 'screener' && (
          <Screener job={screenRun} strategies={strategies} />
        )}
        {page === 'analysis' && (
          <Analysis key={`${arg}/${profile ?? ''}/${methods?.entry_mode ?? ''}/${methods?.growth_basis ?? ''}`}
            initialTickers={arg} initialProfile={profile} initialMethods={methods}
            strategies={strategies} job={analysisRun} onApiError={onApiError} />
        )}
        {page === 'history' && <History ticker={arg} onApiError={onApiError} />}
        {page === 'watchlist' && <Watchlist defaultProfile={strategies?.default_profile} onApiError={onApiError} />}
        {page === 'logs' && <Logs onApiError={onApiError} />}
        {page === 'settings' && (
          <Settings onApiError={onApiError} onSaved={() => setSettingsRevision((revision) => revision + 1)} />
        )}
        </div>
      </main>
    </>
  )
}

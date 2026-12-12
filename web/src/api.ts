import type { AnalyzeOut, AppConfig, ArchivedAnalysis, HistoryEdit, HistoryRow, LogOut, PinStatus, PlusSample, PortfolioPosition, Profile, RunMethodOverrides, Running, ScreenOut, Strategies } from './types'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

const tokenKey = 'ilovestock.session'

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const url = new URL(path, window.location.origin)
  if (url.origin !== window.location.origin) throw new Error('Invalid API origin')
  const headers = new Headers()
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  const token = sessionStorage.getItem(tokenKey)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const res = await fetch(url, {
    method,
    headers,
    credentials: 'omit',
    redirect: 'error',
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) {
    let message = res.statusText
    try {
      const { detail } = await res.json()
      message = typeof detail === 'string' ? detail : JSON.stringify(detail)
    } catch {
      // non-JSON error body: keep the status text
    }
    throw new ApiError(res.status, message)
  }
  return res
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await send(method, path, body)
  return (res.status === 204 ? undefined : await res.json()) as T
}

async function openSession(path: string, body: unknown) {
  const res = await send('POST', path, body)
  const token = res.headers.get('X-Session-Token')
  if (!token) throw new Error('Missing session token')
  sessionStorage.setItem(tokenKey, token)
}

export const api = {
  pinStatus: () => request<PinStatus>('GET', '/api/pin/status'),
  unlock: (pin: string) => openSession('/api/pin/unlock', { pin }),
  lock: async () => {
    await request<void>('POST', '/api/pin/lock')
    sessionStorage.removeItem(tokenKey)
  },
  changePin: (current_pin: string, new_pin: string) =>
    openSession('/api/pin/change', { current_pin, new_pin }),
  getConfig: () => request<AppConfig>('GET', '/api/config'),
  putConfig: (cfg: AppConfig) => request<AppConfig>('PUT', '/api/config', cfg),
  strategies: () => request<Strategies>('GET', '/api/strategies'),
  analyze: (tickers: string[], finviz_url: string | null, allow_missing: boolean, profile?: Profile, methods?: RunMethodOverrides, run_id?: string) =>
    request<AnalyzeOut>('POST', '/api/analyze', { tickers, finviz_url, allow_missing, profile, ...methods, run_id }),
  screen: (max: number, include_large: boolean, profile?: Profile, methods?: RunMethodOverrides,
    sample?: Partial<PlusSample>, run_id?: string) =>
    request<ScreenOut>('POST', '/api/screen', { max, include_large, profile, ...methods, ...sample, run_id }),
  history: () => request<HistoryRow[]>('GET', '/api/history'),
  archivedAnalyses: (evaluation = false) =>
    request<ArchivedAnalysis[]>('GET', evaluation ? '/api/history/archived?evaluation=true' : '/api/history/archived'),
  editHistory: (id: string, changes: HistoryEdit) => request<HistoryRow>('PATCH', `/api/history/${encodeURIComponent(id)}`, changes),
  deleteHistory: (id: string) => request<void>('DELETE', `/api/history/${encodeURIComponent(id)}`),
  deleteTickerHistory: (ticker: string) =>
    request<void>('DELETE', `/api/history?ticker=${encodeURIComponent(ticker)}`),
  deleteHistoryMany: (ids: string[]) => request<void>('POST', '/api/history/delete', { ids }),
  clearHistory: () => request<void>('POST', '/api/history/clear'),
  historyPdf: (title: 'History' | 'Watchlist', ids: string[]) =>
    send('POST', '/api/history/pdf', { title, ids }).then((r) => r.blob()),
  portfolio: () => request<PortfolioPosition[]>('GET', '/api/portfolio'),
  recordPurchase: (position: PortfolioPosition) => request<PortfolioPosition[]>('POST', '/api/portfolio', position),
  editPosition: ({ ticker, ...size }: PortfolioPosition) =>
    request<PortfolioPosition[]>('PUT', `/api/portfolio/${encodeURIComponent(ticker)}`, size),
  removePosition: (ticker: string) =>
    request<PortfolioPosition[]>('DELETE', `/api/portfolio/${encodeURIComponent(ticker)}`),
  progress: (runId?: string) => request<Running>('GET', runId ? `/api/progress?run_id=${encodeURIComponent(runId)}` : '/api/progress'),
  stopRun: (id: string) => request<void>('POST', `/api/progress/${encodeURIComponent(id)}/stop`),
  log: () => request<LogOut>('GET', '/api/log'),
  logCsv: () => send('GET', '/api/log/csv').then((r) => r.blob()),
  watchlist: () => request<string[]>('GET', '/api/watchlist'),
  watch: (ticker: string) => request<string[]>('PUT', `/api/watchlist/${encodeURIComponent(ticker)}`),
  unwatch: (ticker: string) => request<string[]>('DELETE', `/api/watchlist/${encodeURIComponent(ticker)}`),
}

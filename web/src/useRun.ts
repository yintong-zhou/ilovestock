import { useRef, useState } from 'react'

import { api, ApiError } from './api'

interface RunState<T> {
  id: string | null
  result: T | null
  error: string
  stopped: boolean
  stopping: boolean
}

const idle = { id: null, result: null, error: '', stopped: false, stopping: false }

export function useRun<T>(onApiError: (error: unknown) => void) {
  const [state, setState] = useState<RunState<T>>(idle)
  const active = useRef<string | null>(null)

  async function start(request: (id: string) => Promise<T>) {
    if (active.current) return
    const id = crypto.randomUUID()
    active.current = id
    setState((previous) => ({ ...idle, id, result: previous.result }))
    try {
      const result = await request(id)
      if (active.current === id) setState({ ...idle, result })
    } catch (error) {
      if (active.current !== id) return
      const stopped = error instanceof ApiError && error.status === 409 && error.message === 'Run stopped'
      setState((previous) => ({
        ...idle,
        result: previous.result,
        stopped,
        error: stopped ? '' : (error as Error).message,
      }))
      if (!stopped) onApiError(error)
    } finally {
      if (active.current === id) active.current = null
    }
  }

  async function stop() {
    const id = active.current
    if (!id) return
    setState((previous) => ({ ...previous, stopping: true, error: '' }))
    try {
      await api.stopRun(id)
    } catch (error) {
      if (active.current !== id) return
      if (error instanceof ApiError && error.status === 404) return // the run has finished
      setState((previous) => ({
        ...previous,
        stopping: false,
        error: `Could not stop the run. ${(error as Error).message}`,
      }))
      onApiError(error)
    }
  }

  function reset() {
    active.current = null
    setState(idle)
  }

  return { ...state, start, stop, reset }
}

export type Run<T> = ReturnType<typeof useRun<T>>

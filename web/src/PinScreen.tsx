import { type FormEvent, type ReactNode, useState } from 'react'
import { Trans, useTranslation } from 'react-i18next'

import { ApiError, api } from './api'
import { Button, Field, inputClass, Message } from './components'
import { Wordmark } from './Sidebar'

const pinInput =
  `${inputClass} h-12 text-center text-2xl tracking-[0.2em] [text-indent:0.2em]`

function Card({ title, children, onSubmit }: { title: string; children: ReactNode; onSubmit?: (e: FormEvent) => void }) {
  const Tag = onSubmit ? 'form' : 'section'
  return (
    <main className="flex min-h-dvh items-center justify-center bg-canvas p-4">
      <Tag onSubmit={onSubmit} className="w-full max-w-sm rounded-md border border-line bg-panel p-6 sm:p-8">
        <Wordmark />
        <h1 className="mt-6 font-heading text-2xl font-bold">{title}</h1>
        {children}
      </Tag>
    </main>
  )
}

export default function PinScreen({ mode, onUnlocked }: { mode: 'setup' | 'unlock'; onUnlocked: () => void }) {
  const { t } = useTranslation()
  const [pin, setPin] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  // The PIN is set in the terminal, so no other program on this computer can claim the app first.
  if (mode === 'setup')
    return (
      <Card title={t('pin.noneTitle')}>
        <p className="mt-2 text-muted">
          <Trans i18nKey="pin.noneBody" values={{ cmd: 'ilovestock serve' }} components={{ code: <code className="text-text" /> }} />
        </p>
      </Card>
    )

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await api.unlock(pin)
      onUnlocked()
    } catch (err) {
      // 401 = wrong PIN, 422 = not 4-8 digits; 429 (throttled) and network errors keep their text
      const wrong = err instanceof ApiError && (err.status === 401 || err.status === 422)
      setError(wrong ? t('pin.wrong') : (err as Error).message)
      setPin('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title={t('pin.enter')} onSubmit={submit}>
      <div className="mt-4">
        <Field label={t('pin.title')}>
          <input
            className={pinInput}
            type="password"
            inputMode="numeric"
            autoComplete="off"
            maxLength={8}
            autoFocus
            value={pin}
            onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))}
          />
        </Field>
      </div>
      {error && <Message kind="error">{error}</Message>}
      <Button type="submit" disabled={busy || !pin} className="mt-6 w-full">
        {t('pin.unlock')}
      </Button>
      <p className="mt-6 text-sm text-muted">
        <Trans i18nKey="pin.forgot" values={{ cmd: 'ilovestock pin reset' }} components={{ code: <code className="text-text" /> }} />
      </p>
    </Card>
  )
}

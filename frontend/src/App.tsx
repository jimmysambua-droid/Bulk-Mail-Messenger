import { useCallback, useEffect, useState } from 'react'
import { Toaster } from 'sonner'
import { Logo, Spinner } from '@/components/common'
import { Button } from '@/components/ui/button'
import { TooltipProvider } from '@/components/ui/tooltip'
import { ConnectionPage } from '@/pages/ConnectionPage'
import { MailPage } from '@/pages/MailPage'
import { api, errorMessage } from '@/services/api'
import type { OutlookStatus } from '@/types'

export function App() {
  const [status, setStatus] = useState<OutlookStatus | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      setStatus(await api.outlook.status())
      setError(null)
    } catch (failure) {
      setError(errorMessage(failure))
    }
  }, [])

  useEffect(() => {
    void load()
    return window.bmm?.onBackendDown(() => setError('The mail service stopped unexpectedly.'))
  }, [load])

  const retry = async () => {
    await window.bmm?.restartBackend()
    await load()
  }

  return (
    <TooltipProvider delayDuration={400}>
      {error ? (
        <main className="flex h-full flex-col items-center justify-center gap-4 p-8 text-center">
          <Logo className="size-12" />
          <p role="alert">{error}</p>
          <Button onClick={() => void retry()}>Try again</Button>
        </main>
      ) : !status ? (
        <main className="flex h-full flex-col items-center justify-center gap-4">
          <Logo className="size-12" />
          <Spinner label="Starting" />
        </main>
      ) : status.connected ? (
        <MailPage account={status} onAccountChange={() => void load()} />
      ) : (
        <ConnectionPage status={status} onConnected={() => void load()} />
      )}
      <Toaster position="bottom-right" richColors closeButton />
    </TooltipProvider>
  )
}

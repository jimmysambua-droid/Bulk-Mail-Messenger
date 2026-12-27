import { useCallback, useEffect, useRef, useState } from 'react'
import { api, errorMessage } from '@/services/api'
import type { ConnectResult, SignInState } from '@/types'

const POLL_INTERVAL = 1500

interface Provider {
  start: (email: string) => Promise<ConnectResult>
  status: () => Promise<{ connected: boolean; sign_in: SignInState }>
}

const providers: Record<'microsoft' | 'google', Provider> = {
  microsoft: { start: api.outlook.signIn, status: api.outlook.status },
  google: { start: () => api.sheets.connect(), status: api.sheets.status },
}

/** Opens a provider's sign-in page in the browser and waits for the backend to receive the result. */
export function useSignIn(provider: keyof typeof providers, onConnected: () => void) {
  const [waiting, setWaiting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const done = useRef(onConnected)
  done.current = onConnected

  useEffect(() => {
    if (!waiting) return
    let active = true
    const timer = setInterval(async () => {
      try {
        const status = await providers[provider].status()
        if (!active) return
        if (status.sign_in.state === 'waiting') return
        setWaiting(false)
        // While reconnecting, the old account still counts as connected, so check for a failure first.
        if (status.sign_in.error || !status.connected) setError(status.sign_in.error ?? 'Sign-in was not completed.')
        else done.current()
      } catch {
        // The next poll tries again.
      }
    }, POLL_INTERVAL)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [waiting, provider])

  const start = useCallback(
    async (email = '') => {
      setError(null)
      // Browsers only allow a new tab during the click itself; the desktop app opens the system browser.
      const tab = window.bmm ? null : window.open('', '_blank')
      try {
        const { auth_url } = await providers[provider].start(email)
        if (!auth_url) throw new Error('No sign-in address was returned.')
        if (tab) {
          tab.opener = null
          tab.location.href = auth_url
        } else {
          window.open(auth_url, '_blank')
        }
        setWaiting(true)
      } catch (failure) {
        tab?.close()
        setError(errorMessage(failure))
      }
    },
    [provider],
  )

  const cancel = useCallback(() => setWaiting(false), [])
  return { start, cancel, waiting, error }
}

import { Eye, EyeOff } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Field, Logo, Notice, Spinner } from '@/components/common'
import { AppRegistration } from '@/components/Settings/AppRegistration'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useSignIn } from '@/hooks/useSignIn'
import { api, errorMessage } from '@/services/api'
import type { OutlookStatus } from '@/types'

function MicrosoftMark() {
  return (
    <svg viewBox="0 0 21 21" className="size-4" aria-hidden>
      <path fill="#f25022" d="M0 0h10v10H0z" />
      <path fill="#7fba00" d="M11 0h10v10H11z" />
      <path fill="#00a4ef" d="M0 11h10v10H0z" />
      <path fill="#ffb900" d="M11 11h10v10H11z" />
    </svg>
  )
}

export function ConnectionPage({ status, onConnected }: { status: OutlookStatus; onConnected: () => void }) {
  const [email, setEmail] = useState(status.email ?? '')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [connecting, setConnecting] = useState(false)
  const [error, setError] = useState<string | null>(status.sign_in.error)
  const [setupOpen, setSetupOpen] = useState(false)
  const [configured, setConfigured] = useState(status.oauth_configured)
  const signIn = useSignIn('microsoft', onConnected)

  const startSignIn = () => {
    setError(null)
    if (configured) void signIn.start(email.trim())
    else setSetupOpen(true)
  }

  const connect = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setConnecting(true)
    try {
      await api.outlook.connectWithPassword(email.trim(), password)
      setPassword('')
      onConnected()
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setConnecting(false)
    }
  }

  const problem = error ?? signIn.error
  const busy = connecting || signIn.waiting

  return (
    <main className="scroll-thin flex h-full items-start justify-center overflow-y-auto px-4 py-[8vh]">
      <div className="w-full max-w-[400px] rounded-lg border bg-background p-8 shadow-sm">
        <Logo className="mb-5 size-10" />
        <h1 className="text-xl font-semibold">Connect your Outlook account</h1>
        <p className="mt-1 mb-6 text-muted-foreground">Bulk Mail Messenger reads and sends mail from this account.</p>

        <form onSubmit={(event) => void connect(event)} className="grid gap-4">
          <Field label="Email address" htmlFor="email">
            <Input
              id="email"
              type="email"
              autoComplete="username"
              autoFocus
              required
              placeholder="you@outlook.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </Field>

          <Button type="button" variant="outline" disabled={busy} onClick={startSignIn}>
            <MicrosoftMark /> Sign in with Microsoft
          </Button>

          {setupOpen && !configured && (
            <div className="rounded-md border bg-muted p-3">
              <AppRegistration
                provider="microsoft"
                onSaved={() => {
                  setConfigured(true)
                  setSetupOpen(false)
                }}
              />
            </div>
          )}

          <div className="flex items-center gap-3 text-xs text-muted-foreground">
            <span className="h-px flex-1 bg-border" /> or use an app password <span className="h-px flex-1 bg-border" />
          </div>

          <Field
            label="App password"
            htmlFor="password"
            hint="Only for accounts whose administrator still allows it. Microsoft no longer accepts app passwords for Outlook.com, Hotmail or Live accounts."
          >
            <div className="relative">
              <Input
                id="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="off"
                required
                className="pr-10"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
              <button
                type="button"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                aria-pressed={showPassword}
                className="absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-md text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                onClick={() => setShowPassword(!showPassword)}
              >
                {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
              </button>
            </div>
          </Field>

          <Button type="submit" disabled={busy}>
            Connect
          </Button>
        </form>

        <div className="mt-4 min-h-5" aria-live="polite">
          {signIn.waiting ? (
            <div className="flex items-center justify-between">
              <Spinner label="Finish signing in, in your browser" />
              <Button variant="link" size="xs" onClick={signIn.cancel}>
                Cancel
              </Button>
            </div>
          ) : connecting ? (
            <Spinner label="Testing the connection" />
          ) : problem ? (
            <Notice tone="error">{problem}</Notice>
          ) : (
            <span className="flex items-center gap-2 text-muted-foreground">
              <span className="size-2 rounded-full bg-[#a0a0a0]" /> Not connected
            </span>
          )}
        </div>
      </div>
    </main>
  )
}

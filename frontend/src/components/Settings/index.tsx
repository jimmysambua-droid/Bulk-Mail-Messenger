import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Field, Notice, Spinner } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { useSignIn } from '@/hooks/useSignIn'
import { api, errorMessage } from '@/services/api'
import type { AppSettings, GoogleStatus, OutlookStatus } from '@/types'
import { AppRegistration } from './AppRegistration'

interface Props {
  account: OutlookStatus
  onClose: () => void
  onReconnect: () => void
  onDisconnect: () => void
  onEditTemplate: () => void
}

export function SettingsDialog({ account, onClose, onReconnect, onDisconnect, onEditTemplate }: Props) {
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [google, setGoogle] = useState<GoogleStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [advanced, setAdvanced] = useState(false)

  const load = useCallback(async () => {
    try {
      const [nextSettings, nextGoogle] = await Promise.all([api.settings.get(), api.sheets.status()])
      setSettings(nextSettings)
      setGoogle(nextGoogle)
      setError(null)
    } catch (failure) {
      setError(errorMessage(failure))
    }
  }, [])
  useEffect(() => void load(), [load])
  const signIn = useSignIn('google', () => void load())

  const disconnectGoogle = async () => {
    try {
      setGoogle(await api.sheets.disconnect())
    } catch (failure) {
      toast.error(errorMessage(failure))
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="scroll-thin max-h-[86vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Settings</DialogTitle>
          <DialogDescription className="sr-only">Accounts, template and sending limits</DialogDescription>
        </DialogHeader>
        {error && <Notice tone="error">{error}</Notice>}
        {!settings || !google ? (
          !error && <Spinner label="Loading" />
        ) : (
          <div className="divide-y [&>*]:py-4 [&>*:first-child]:pt-0">
            <SettingRow title="Outlook account" value={account.email}>
              {account.method === 'oauth' && (
                <Button size="sm" variant="outline" onClick={onReconnect}>
                  Reconnect
                </Button>
              )}
              <Button size="sm" variant="outline" onClick={onDisconnect}>
                Disconnect
              </Button>
            </SettingRow>
            <SettingRow
              title="Google account"
              value={signIn.waiting ? 'Finish signing in, in your browser' : google.connected ? google.email : 'Not connected'}
            >
              {google.connected ? (
                <Button size="sm" variant="outline" onClick={() => void disconnectGoogle()}>
                  Disconnect
                </Button>
              ) : (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={signIn.waiting}
                  onClick={() => (google.oauth_configured ? void signIn.start() : setAdvanced(true))}
                >
                  Connect
                </Button>
              )}
            </SettingRow>
            {signIn.error && <Notice tone="error">{signIn.error}</Notice>}
            <SettingRow title="Default email template" value="Used for bulk sending">
              <Button size="sm" variant="outline" onClick={onEditTemplate}>
                Edit
              </Button>
            </SettingRow>
            <SendingForm settings={settings} onSaved={setSettings} />
            <div>
              <Button variant="link" size="sm" className="px-0" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}>
                Sign-in setup
              </Button>
              {advanced && (
                <div className="mt-3 grid gap-6">
                  <AppRegistration provider="microsoft" clientId={settings.microsoft_client_id} onSaved={() => void load()} />
                  <AppRegistration
                    provider="google"
                    clientId={settings.google_client_id}
                    secretSet={settings.google_client_secret_set}
                    onSaved={() => void load()}
                  />
                </div>
              )}
            </div>
            <p className="text-muted-foreground">Bulk Mail Messenger {settings.version}</p>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}

function SettingRow({ title, value, children }: { title: string; value: string | null; children: ReactNode }) {
  return (
    <div className="flex items-center gap-2">
      <div className="min-w-0 flex-1">
        <p className="font-medium">{title}</p>
        <p className="truncate text-muted-foreground">{value}</p>
      </div>
      {children}
    </div>
  )
}

function SendingForm({ settings, onSaved }: { settings: AppSettings; onSaved: (settings: AppSettings) => void }) {
  const [interval, setInterval] = useState(String(settings.interval_seconds))
  const [limit, setLimit] = useState(String(settings.daily_limit))
  const [timezone, setTimezone] = useState(settings.timezone)
  const [saving, setSaving] = useState(false)
  const [zones] = useState(() => Intl.supportedValuesOf('timeZone'))

  const save = async (event: FormEvent) => {
    event.preventDefault()
    setSaving(true)
    try {
      onSaved(await api.settings.update({ interval_seconds: Number(interval), daily_limit: Number(limit), timezone }))
      toast.success('Settings saved')
    } catch (failure) {
      toast.error(errorMessage(failure))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={(event) => void save(event)} className="grid grid-cols-2 gap-4">
      <Field label="Seconds between emails" htmlFor="interval" hint="Slower is safer for your account.">
        <Input id="interval" type="number" min={2} max={3600} required value={interval} onChange={(event) => setInterval(event.target.value)} />
      </Field>
      <Field label="Daily sending limit" htmlFor="limit" hint="Sending pauses when it's reached.">
        <Input id="limit" type="number" min={1} max={10000} required value={limit} onChange={(event) => setLimit(event.target.value)} />
      </Field>
      <Field label="Timezone for sheet timestamps" htmlFor="timezone" className="col-span-2">
        <select
          id="timezone"
          value={timezone}
          onChange={(event) => setTimezone(event.target.value)}
          className="h-9 rounded-md border border-input bg-transparent px-2 outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
        >
          <option value="system">This computer ({settings.system_timezone})</option>
          {zones.map((zone) => (
            <option key={zone} value={zone}>
              {zone}
            </option>
          ))}
        </select>
      </Field>
      <Button type="submit" size="sm" className="justify-self-start" disabled={saving}>
        Save
      </Button>
    </form>
  )
}

import { useId, useState } from 'react'
import { toast } from 'sonner'
import { Field } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { api, errorMessage } from '@/services/api'
import type { SettingsUpdate } from '@/types'

/** The one-time client IDs that let this copy of the app open Microsoft or Google sign-in. */
export function AppRegistration({
  provider,
  clientId = '',
  secretSet = false,
  onSaved,
}: {
  provider: 'microsoft' | 'google'
  clientId?: string
  secretSet?: boolean
  onSaved: () => void
}) {
  const [newId, setNewId] = useState(clientId)
  const [secret, setSecret] = useState('')
  const [saving, setSaving] = useState(false)
  const field = useId()
  const microsoft = provider === 'microsoft'

  const save = async () => {
    setSaving(true)
    try {
      const update: SettingsUpdate = microsoft
        ? { microsoft_client_id: newId.trim() }
        : { google_client_id: newId.trim(), ...(secret ? { google_client_secret: secret.trim() } : {}) }
      await api.settings.update(update)
      setSecret('')
      toast.success(`${microsoft ? 'Microsoft' : 'Google'} sign-in is set up`)
      onSaved()
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="grid gap-3 text-left">
      <p className="text-muted-foreground">
        {microsoft ? (
          <>
            One-time setup: in the Azure portal, open <b>App registrations</b>, add a <b>Mobile and desktop</b> platform
            with redirect <code>http://localhost</code>, and paste the application (client) ID here.
          </>
        ) : (
          <>
            One-time setup: in Google Cloud, enable the Sheets and Drive APIs, create an OAuth client of type{' '}
            <b>Desktop app</b>, and paste its ID and secret here.
          </>
        )}{' '}
        The README has the steps.
      </p>
      <Field label={microsoft ? 'Microsoft application (client) ID' : 'Google client ID'} htmlFor={`${field}-id`}>
        <Input id={`${field}-id`} value={newId} onChange={(event) => setNewId(event.target.value)} spellCheck={false} />
      </Field>
      {!microsoft && (
        <Field label="Google client secret" htmlFor={`${field}-secret`}>
          <Input
            id={`${field}-secret`}
            type="password"
            autoComplete="off"
            value={secret}
            placeholder={secretSet ? 'Saved. Enter a new one to replace it.' : ''}
            onChange={(event) => setSecret(event.target.value)}
          />
        </Field>
      )}
      <Button
        size="sm"
        className="justify-self-start"
        disabled={saving || !newId.trim() || (!microsoft && !secretSet && !secret)}
        onClick={() => void save()}
      >
        Save
      </Button>
    </div>
  )
}

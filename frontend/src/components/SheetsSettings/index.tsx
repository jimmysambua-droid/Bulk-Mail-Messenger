import { CircleCheck, FileSpreadsheet, Link2, SlidersHorizontal } from 'lucide-react'
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Empty, Field, Notice, Spinner } from '@/components/common'
import { AppRegistration } from '@/components/Settings/AppRegistration'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { useSignIn } from '@/hooks/useSignIn'
import { api, errorMessage, needsSignIn } from '@/services/api'
import type {
  Contact,
  ContactField,
  EmailContent,
  GoogleStatus,
  Job,
  MessageSummary,
  SheetPreview,
  SheetSource,
  SpreadsheetFile,
  SpreadsheetInfo,
} from '@/types'
import { plural } from '@/utils/format'
import { bodyContent } from '@/utils/html'
import { ContactsTable } from './ContactsTable'
import { ReviewDialog } from './ReviewDialog'

interface Props {
  accountEmail: string
  jobActive: boolean
  onClose: () => void
  onStarted: (job: Job) => void
  onEditTemplate: () => void
}

const contactFields: { id: ContactField; label: string }[] = [
  { id: 'name', label: 'Name' },
  { id: 'email', label: 'Email' },
  { id: 'phone', label: 'Phone' },
  { id: 'linkedin', label: 'LinkedIn' },
  { id: 'stack', label: 'Stack' },
  { id: 'location', label: 'Location' },
  { id: 'status', label: 'Status' },
]

export function SheetsSettings({ onClose, ...props }: Props) {
  const [status, setStatus] = useState<GoogleStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [session, setSession] = useState(0)

  const load = useCallback(() => {
    api.sheets
      .status()
      .then((next) => {
        setStatus(next)
        setError(null)
      })
      .catch((failure) => setError(errorMessage(failure)))
  }, [])
  useEffect(load, [load])

  return (
    <Sheet open onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full gap-0 sm:max-w-[860px]">
        <SheetHeader className="border-b px-6 py-4">
          <SheetTitle className="text-base">Send to contacts from Google Sheets</SheetTitle>
          <SheetDescription>Choose the sheet and rows, check the contacts, then review before anything is sent.</SheetDescription>
        </SheetHeader>
        {error ? (
          <div className="p-6">
            <Notice tone="error">{error}</Notice>
          </div>
        ) : !status ? (
          <Spinner label="Loading" className="p-6" />
        ) : status.connected ? (
          <Configure key={session} status={status} onDisconnected={load} onReconnected={() => setSession(session + 1)} {...props} />
        ) : (
          <ConnectGoogle status={status} onChange={load} />
        )}
      </SheetContent>
    </Sheet>
  )
}

function ConnectGoogle({ status, onChange }: { status: GoogleStatus; onChange: () => void }) {
  const signIn = useSignIn('google', onChange)
  const problem = signIn.error ?? status.sign_in.error
  return (
    <div className="scroll-thin flex-1 overflow-y-auto">
      <Empty icon={FileSpreadsheet} title="Connect your Google account">
        <div className="grid justify-items-center gap-4 pt-1">
          <p>The app reads your contacts from a sheet and writes only to its Status column.</p>
          {signIn.waiting ? (
            <>
              <Spinner label="Finish signing in, in your browser" />
              <Button variant="link" size="xs" onClick={signIn.cancel}>
                Cancel
              </Button>
            </>
          ) : status.oauth_configured ? (
            <Button onClick={() => void signIn.start()}>Connect Google account</Button>
          ) : (
            <div className="rounded-md border bg-muted p-3 text-foreground">
              <AppRegistration provider="google" onSaved={onChange} />
            </div>
          )}
          {problem && <Notice tone="error">{problem}</Notice>}
        </div>
      </Empty>
    </div>
  )
}

function Configure({
  status,
  accountEmail,
  jobActive,
  onStarted,
  onEditTemplate,
  onDisconnected,
  onReconnected,
}: Omit<Props, 'onClose'> & { status: GoogleStatus; onDisconnected: () => void; onReconnected: () => void }) {
  const [files, setFiles] = useState<SpreadsheetFile[] | null>(null)
  const [url, setUrl] = useState('')
  const [info, setInfo] = useState<SpreadsheetInfo | null>(null)
  const [sheetId, setSheetId] = useState<number | null>(null)
  const [headerRow, setHeaderRow] = useState('1')
  const [startRow, setStartRow] = useState('2')
  const [endRow, setEndRow] = useState('')
  const [count, setCount] = useState('')
  const [mapping, setMapping] = useState<SheetSource['mapping']>({})
  const [mappingOpen, setMappingOpen] = useState(false)
  const [preview, setPreview] = useState<{ source: SheetSource; data: SheetPreview } | null>(null)
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState<'spreadsheet' | 'contacts' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [signInNeeded, setSignInNeeded] = useState(false)
  const signIn = useSignIn('google', onReconnected)
  const [reviewing, setReviewing] = useState(false)
  const [content, setContent] = useState<EmailContent | null>(null)

  const openSpreadsheet = useCallback(async (urlOrId: string, preferredSheet?: number) => {
    setBusy('spreadsheet')
    setError(null)
    setPreview(null)
    setMapping({})
    try {
      const next = await api.sheets.worksheets(urlOrId)
      const tab = Number(urlOrId.match(/[#&?]gid=(\d+)/)?.[1] ?? NaN)
      const wanted = preferredSheet ?? tab
      setInfo(next)
      setSheetId((next.worksheets.find((sheet) => sheet.id === wanted) ?? next.worksheets[0])?.id ?? null)
      return true
    } catch (failure) {
      setInfo(null)
      setError(errorMessage(failure))
      setSignInNeeded(needsSignIn(failure))
      return false
    } finally {
      setBusy(null)
    }
  }, [])

  // Start where the last session left off.
  useEffect(() => {
    void api.settings
      .get()
      .then(async ({ last_source: last }) => {
        if (!last || !(await openSpreadsheet(last.spreadsheet_id, last.sheet_id))) return
        setHeaderRow(String(last.header_row))
        setStartRow(String(last.start_row))
        setEndRow(last.end_row ? String(last.end_row) : '')
        setCount(last.count ? String(last.count) : '')
        setMapping(last.mapping)
      })
      .catch(() => undefined)
    // Listing needs an optional Drive permission; pasting a link works without it.
    api.sheets
      .spreadsheets()
      .then((result) => setFiles(result.items))
      .catch((failure) => {
        setFiles([])
        if (!needsSignIn(failure)) return
        setError(errorMessage(failure))
        setSignInNeeded(true)
      })
  }, [openSpreadsheet])

  const openUrl = (event: FormEvent) => {
    event.preventDefault()
    if (url.trim()) void openSpreadsheet(url.trim())
  }

  // Editing the count moves the end row, and the other way round, so the two always agree.
  const changeStart = (value: string) => {
    setStartRow(value)
    if (Number(value) && Number(count)) setEndRow(String(Number(value) + Number(count) - 1))
  }
  const changeEnd = (value: string) => {
    setEndRow(value)
    const next = Number(value) - Number(startRow) + 1
    setCount(value && next > 0 ? String(next) : '')
  }
  const changeCount = (value: string) => {
    setCount(value)
    setEndRow(Number(value) > 0 && Number(startRow) ? String(Number(startRow) + Number(value) - 1) : '')
  }

  const loadContacts = async (nextMapping = mapping) => {
    if (!info || sheetId === null) return
    const source: SheetSource = {
      spreadsheet_id: info.id,
      sheet_id: sheetId,
      header_row: Number(headerRow),
      start_row: Number(startRow),
      end_row: endRow ? Number(endRow) : null,
      count: count ? Number(count) : null,
      mapping: nextMapping,
    }
    setBusy('contacts')
    setError(null)
    try {
      const data = await api.sheets.preview(source)
      setPreview({ source, data })
      setSelected(new Set(data.contacts.filter((contact) => contact.eligibility === 'eligible').map((contact) => contact.row)))
      void api.settings.update({ last_source: source }).catch(() => undefined)
    } catch (failure) {
      setPreview(null)
      setError(errorMessage(failure))
      setSignInNeeded(needsSignIn(failure))
    } finally {
      setBusy(null)
    }
  }

  const changeMapping = (field: ContactField, value: string) => {
    const next = { ...mapping, [field]: value === 'none' ? null : Number(value) }
    setMapping(next)
    void loadContacts(next)
  }

  const contacts = preview?.data.contacts ?? []
  const eligible = contacts.filter((contact) => contact.eligibility === 'eligible')
  const chosen = contacts.filter((contact) => selected.has(contact.row))
  const missingColumns = preview
    ? (['email', 'status'] as const).filter((field) => preview.data.mapping[field] === null).map((field) => (field === 'email' ? 'Email' : 'Status'))
    : []

  const toggle = (row: number) => {
    const next = new Set(selected)
    if (!next.delete(row)) next.add(row)
    setSelected(next)
  }
  const toggleAll = () => {
    const all = eligible.every((contact) => selected.has(contact.row))
    setSelected(new Set(all ? [] : eligible.map((contact) => contact.row)))
  }
  const optOut = async (contact: Contact, optedOut: boolean) => {
    try {
      await api.email.optOut(contact.email, optedOut)
      toast.success(optedOut ? `${contact.email} won't be emailed` : `${contact.email} can be emailed again`)
      await loadContacts()
    } catch (failure) {
      toast.error(errorMessage(failure))
    }
  }

  const disconnect = async () => {
    try {
      await api.sheets.disconnect()
      onDisconnected()
    } catch (failure) {
      toast.error(errorMessage(failure))
    }
  }

  const stale = () => preview && setPreview(null)

  return (
    <>
      <div className="scroll-thin flex-1 overflow-y-auto px-6 py-5">
        <p className="mb-5 flex items-center gap-2">
          <CircleCheck className="size-4 text-success" />
          <span className="truncate">Connected as {status.email}</span>
          <Button variant="link" size="xs" onClick={() => void disconnect()}>
            Disconnect
          </Button>
        </p>

        <Section title="Spreadsheet">
          <form onSubmit={openUrl} className="flex items-end gap-2">
            <Field label="Google Sheets link" htmlFor="sheet-url" className="flex-1">
              <Input
                id="sheet-url"
                placeholder="https://docs.google.com/spreadsheets/d/…"
                value={url}
                onChange={(event) => setUrl(event.target.value)}
              />
            </Field>
            <Button type="submit" variant="outline" disabled={!url.trim() || busy !== null}>
              <Link2 /> Open
            </Button>
          </form>
          <div className="mt-3 grid grid-cols-2 gap-3">
            <Field label="Or choose a spreadsheet" htmlFor="sheet-file">
              <Select value={info?.id ?? ''} onValueChange={(value) => void openSpreadsheet(value)} disabled={busy !== null}>
                <SelectTrigger id="sheet-file" className="w-full">
                  <SelectValue placeholder={files === null ? 'Loading…' : files.length ? 'Select' : 'None found. Paste a link instead.'} />
                </SelectTrigger>
                <SelectContent>
                  {info && !files?.some((file) => file.id === info.id) && <SelectItem value={info.id}>{info.title}</SelectItem>}
                  {files?.map((file) => (
                    <SelectItem key={file.id} value={file.id}>
                      {file.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label="Worksheet" htmlFor="sheet-tab">
              <Select
                value={sheetId === null ? '' : String(sheetId)}
                disabled={!info || busy !== null}
                onValueChange={(value) => {
                  setSheetId(Number(value))
                  setMapping({})
                  stale()
                }}
              >
                <SelectTrigger id="sheet-tab" className="w-full">
                  <SelectValue placeholder="Open a spreadsheet first" />
                </SelectTrigger>
                <SelectContent>
                  {info?.worksheets.map((sheet) => (
                    <SelectItem key={sheet.id} value={String(sheet.id)}>
                      {sheet.title}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          </div>
        </Section>

        <Section title="Rows">
          <form
            className="flex flex-wrap items-end gap-3"
            onChange={stale}
            onSubmit={(event) => {
              event.preventDefault()
              void loadContacts()
            }}
          >
            <NumberField id="header-row" label="Header row" value={headerRow} onChange={setHeaderRow} required />
            <NumberField id="start-row" label="Start row" value={startRow} onChange={changeStart} required />
            <NumberField id="end-row" label="End row" value={endRow} onChange={changeEnd} placeholder="Last" />
            <NumberField id="row-count" label="Count" value={count} onChange={changeCount} placeholder="All" />
            <Button type="submit" disabled={!info || busy !== null}>
              {busy === 'contacts' ? 'Loading…' : 'Load contacts'}
            </Button>
          </form>
        </Section>

        {(signIn.error ?? error) && (
          <Notice tone="error">
            <div className="flex items-center gap-3">
              <span className="flex-1">{signIn.error ?? error}</span>
              {signInNeeded && (
                <Button size="sm" variant="outline" disabled={signIn.waiting} onClick={() => void signIn.start()}>
                  {signIn.waiting ? 'Waiting for sign-in…' : 'Reconnect'}
                </Button>
              )}
            </div>
          </Notice>
        )}

        {preview ? (
          <Section
            title="Contacts"
            action={
              <Button variant="ghost" size="xs" aria-expanded={mappingOpen} onClick={() => setMappingOpen(!mappingOpen)}>
                <SlidersHorizontal /> Match columns
              </Button>
            }
          >
            {mappingOpen && (
              <div className="mb-3 grid grid-cols-4 gap-3 rounded-md border bg-muted p-3">
                {contactFields.map((field) => (
                  <Field key={field.id} label={field.label} htmlFor={`map-${field.id}`}>
                    <Select
                      value={preview.data.mapping[field.id] === null ? 'none' : String(preview.data.mapping[field.id])}
                      onValueChange={(value) => changeMapping(field.id, value)}
                    >
                      <SelectTrigger id={`map-${field.id}`} size="sm" className="w-full bg-background">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="none">Not in sheet</SelectItem>
                        {preview.data.columns.map((column) => (
                          <SelectItem key={column.index} value={String(column.index)}>
                            {column.letter}: {column.header || '(blank)'}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </Field>
                ))}
              </div>
            )}
            {missingColumns.length > 0 && (
              <div className="mb-3">
                <Notice tone="warning">
                  No {missingColumns.join(' or ')} column was found. Choose it under Match columns
                  {preview.data.mapping.status === null && ', or add a Status column to the sheet so sends can be recorded'}.
                </Notice>
              </div>
            )}
            <p className="mb-2 text-muted-foreground">
              Rows {preview.data.start_row} to {preview.data.end_row}:{' '}
              <b className="font-semibold text-foreground">{eligible.length} eligible</b> of {plural(contacts.length, 'contact')}.
              Tick an already emailed contact to email them again.
            </p>
            {contacts.length ? (
              <ContactsTable
                contacts={contacts}
                selected={selected}
                onToggle={toggle}
                onToggleAll={toggleAll}
                onOptOut={(contact, optedOut) => void optOut(contact, optedOut)}
              />
            ) : (
              <Notice>These rows are empty.</Notice>
            )}
          </Section>
        ) : (
          !error && busy === 'contacts' && <Spinner label="Loading contacts" />
        )}
      </div>

      <footer className="flex items-end gap-3 border-t bg-muted px-6 py-3">
        <TemplatePicker onChange={setContent} onEdit={onEditTemplate} />
        <div className="ml-auto text-right">
          {jobActive && <p className="mb-1 text-xs text-muted-foreground">Finish or stop the current send first.</p>}
          <Button disabled={!chosen.length || !content || jobActive || missingColumns.length > 0} onClick={() => setReviewing(true)}>
            Review {chosen.length ? plural(chosen.length, 'email') : 'emails'}
          </Button>
        </div>
      </footer>

      {reviewing && preview && content && (
        <ReviewDialog
          source={preview.source}
          sheetTitle={`${preview.data.title} › ${preview.data.worksheet}`}
          content={content}
          contacts={chosen}
          accountEmail={accountEmail}
          onClose={() => setReviewing(false)}
          onStarted={onStarted}
        />
      )}
    </>
  )
}

/** Chooses what to send: the default template, or any saved draft. */
function TemplatePicker({ onChange, onEdit }: { onChange: (content: EmailContent | null) => void; onEdit: () => void }) {
  const [choice, setChoice] = useState('default')
  const [subject, setSubject] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<MessageSummary[]>([])

  useEffect(() => {
    api.outlook
      .messages('drafts', '', null)
      .then((page) => setDrafts(page.items))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    let active = true
    onChange(null)
    setSubject(null)
    const load =
      choice === 'default'
        ? api.email.template()
        : api.outlook.message(choice).then((draft) => ({ subject: draft.subject, html: bodyContent(draft.html) }))
    load
      .then(({ subject, html }) => {
        if (!active) return
        setSubject(subject)
        onChange({ subject, html })
      })
      .catch((failure) => active && toast.error(errorMessage(failure)))
    return () => {
      active = false
    }
  }, [choice, onChange])

  return (
    <Field label="Email to send" htmlFor="template" className="w-80">
      <div className="flex gap-1">
        <Select value={choice} onValueChange={setChoice}>
          <SelectTrigger id="template" className="min-w-0 flex-1 bg-background">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="default">Default template{choice === 'default' && subject ? `: ${subject}` : ''}</SelectItem>
            {drafts.map((draft) => (
              <SelectItem key={draft.id} value={draft.id}>
                Draft: {draft.subject || '(No subject)'}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {choice === 'default' && (
          <Button variant="link" className="px-2" onClick={onEdit}>
            Edit
          </Button>
        )}
      </div>
    </Field>
  )
}

function Section({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="mb-6">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="font-semibold">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  )
}

function NumberField({
  id,
  label,
  value,
  onChange,
  ...props
}: {
  id: string
  label: string
  value: string
  onChange: (value: string) => void
  placeholder?: string
  required?: boolean
}) {
  return (
    <Field label={label} htmlFor={id}>
      <Input id={id} type="number" min={1} className="w-24" value={value} onChange={(event) => onChange(event.target.value)} {...props} />
    </Field>
  )
}

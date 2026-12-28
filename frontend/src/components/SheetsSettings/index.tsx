import { CircleCheck, FileSpreadsheet, Link2, Pencil, SlidersHorizontal } from 'lucide-react'
import { type FormEvent, type ReactNode, useCallback, useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { Empty, Field, Notice, Spinner } from '@/components/common'
import { ConfirmDialog, type Confirmation } from '@/components/common/ConfirmDialog'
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
  SheetPreview,
  SheetSource,
  SpreadsheetFile,
  SpreadsheetInfo,
} from '@/types'
import { cn } from '@/utils/cn'
import { plural } from '@/utils/format'
import { usesFirstName, usesFullName, withFirstName } from '@/utils/names'
import { canSelect, ContactsTable } from './ContactsTable'
import { EmailPanel } from './EmailPanel'
import { ReviewDialog } from './ReviewDialog'

interface Props {
  accountEmail: string
  jobActive: boolean
  onClose: () => void
  onStarted: (job: Job) => void
  onTemplateSaved: (content: EmailContent) => void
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
  const [dirty, setDirty] = useState(false)
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null)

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

  const close = () => {
    if (!dirty) return onClose()
    setConfirmation({
      title: 'Discard your changes?',
      description: 'The changes to this email are not saved.',
      action: 'Discard',
      destructive: true,
      onConfirm: onClose,
    })
  }

  return (
    <Sheet open onOpenChange={(open) => !open && close()}>
      <SheetContent className="w-full gap-0 sm:max-w-[min(1320px,96vw)]">
        <SheetHeader className="gap-0.5 border-b px-6 py-3">
          <SheetTitle className="text-base">Send to contacts from Google Sheets</SheetTitle>
          <SheetDescription>Pick the contacts, write the email, then review it before anything is sent.</SheetDescription>
        </SheetHeader>
        {error ? (
          <div className="p-6">
            <Notice tone="error">{error}</Notice>
          </div>
        ) : !status ? (
          <Spinner label="Loading" className="p-6" />
        ) : status.connected ? (
          <Configure status={status} onDisconnected={load} onDirtyChange={setDirty} {...props} />
        ) : (
          <ConnectGoogle status={status} onChange={load} />
        )}
        <ConfirmDialog confirmation={confirmation} onClose={() => setConfirmation(null)} />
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
  onTemplateSaved,
  onDirtyChange,
  onDisconnected,
}: Omit<Props, 'onClose'> & {
  status: GoogleStatus
  onDirtyChange: (dirty: boolean) => void
  onDisconnected: () => void
}) {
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
  const [sourceOpen, setSourceOpen] = useState(true)
  const [linkOpen, setLinkOpen] = useState(false)
  const [preview, setPreview] = useState<{ source: SheetSource; data: SheetPreview } | null>(null)
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [previewRow, setPreviewRow] = useState<number | null>(null)
  // First names corrected by hand. They are kept when the contacts are loaded again.
  const [firstNames, setFirstNames] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState<'spreadsheet' | 'contacts' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [signInNeeded, setSignInNeeded] = useState(false)
  const [session, setSession] = useState(0)
  const signIn = useSignIn('google', () => setSession((current) => current + 1))
  const [reviewing, setReviewing] = useState(false)
  const [content, setContent] = useState<EmailContent | null>(null)

  const changeContent = useCallback(
    (next: EmailContent | null, dirty: boolean) => {
      setContent(next)
      onDirtyChange(dirty)
    },
    [onDirtyChange],
  )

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

  const loadSource = useCallback(async (source: SheetSource) => {
    setBusy('contacts')
    setError(null)
    try {
      const data = await api.sheets.preview(source)
      setPreview({ source, data })
      setSelected(new Set(data.contacts.filter((contact) => contact.eligibility === 'eligible').map((contact) => contact.row)))
      setSourceOpen(false)
      void api.settings.update({ last_source: source }).catch(() => undefined)
    } catch (failure) {
      setPreview(null)
      setSourceOpen(true)
      setError(errorMessage(failure))
      setSignInNeeded(needsSignIn(failure))
    } finally {
      setBusy(null)
    }
  }, [])

  useEffect(() => () => onDirtyChange(false), [onDirtyChange])

  // Start where the last session left off, and again after signing in anew. The email being written stays.
  useEffect(() => {
    setError(null)
    setSignInNeeded(false)
    void api.settings
      .get()
      .then(async ({ last_source: last }) => {
        if (!last || !(await openSpreadsheet(last.spreadsheet_id, last.sheet_id))) return
        setHeaderRow(String(last.header_row))
        setStartRow(String(last.start_row))
        setEndRow(last.end_row ? String(last.end_row) : '')
        setCount(last.count ? String(last.count) : '')
        setMapping(last.mapping)
        await loadSource(last)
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
  }, [openSpreadsheet, loadSource, session])

  const openUrl = (event: FormEvent) => {
    event.preventDefault()
    if (url.trim()) void openSpreadsheet(url.trim()).then((opened) => opened && setLinkOpen(false))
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
    await loadSource({
      spreadsheet_id: info.id,
      sheet_id: sheetId,
      header_row: Number(headerRow),
      start_row: Number(startRow),
      end_row: endRow ? Number(endRow) : null,
      count: count ? Number(count) : null,
      mapping: nextMapping,
    })
  }

  const changeMapping = (field: ContactField, value: string) => {
    const next = { ...mapping, [field]: value === 'none' ? null : Number(value) }
    setMapping(next)
    void loadContacts(next)
  }

  const contacts = useMemo(
    () => (preview?.data.contacts ?? []).map((contact) => withFirstName(contact, firstNames[nameKey(contact)])),
    [preview, firstNames],
  )
  const eligible = contacts.filter((contact) => contact.eligibility === 'eligible')
  const chosen = useMemo(() => contacts.filter((contact) => selected.has(contact.row)), [contacts, selected])
  const reachable = contacts.filter(canSelect)
  const resends = chosen.filter((contact) => contact.eligibility === 'already_sent')
  const previewed = previewRow !== null && reachable.some((contact) => contact.row === previewRow) ? previewRow : ((chosen[0] ?? reachable[0])?.row ?? null)
  const placeholders = contacts.length ? Object.keys(contacts[0].values).sort((a, b) => rank(a) - rank(b)) : undefined
  const blank = !content || !new DOMParser().parseFromString(content.html, 'text/html').body.textContent?.trim()
  const nameless = content && usesFirstName(content) ? chosen.filter((contact) => !contact.first_name).length : 0
  const missingColumns = preview
    ? (['email', 'status'] as const).filter((field) => preview.data.mapping[field] === null).map((field) => (field === 'email' ? 'Email' : 'Status'))
    : []

  const toggle = (row: number) => {
    const next = new Set(selected)
    if (!next.delete(row)) next.add(row)
    setSelected(next)
  }
  const toggleAll = () => {
    const all = reachable.every((contact) => selected.has(contact.row))
    setSelected(new Set(all ? [] : reachable.map((contact) => contact.row)))
  }
  const unselectEmailed = () => setSelected(new Set(chosen.filter((contact) => !resends.includes(contact)).map((contact) => contact.row)))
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

  const summary = jobActive
    ? 'Finish or stop the current send first.'
    : missingColumns.length
      ? `Choose the ${missingColumns.join(' and ')} column first.`
      : !preview
        ? 'Load contacts to continue.'
        : !chosen.length
          ? eligible.length
            ? 'No contacts are selected.'
            : 'Nobody here is due an email. Tick a contact to email them again.'
          : blank
            ? 'Write the email to continue.'
            : !content?.subject
              ? 'Add a subject to continue.'
              : nameless
                ? `${plural(nameless, 'selected contact has', 'selected contacts have')} no first name.`
                : usesFirstName(content)
                  ? 'Each contact gets their own email, with their first name.'
                  : usesFullName(content)
                    ? 'Each contact gets their own email, with their full name.'
                    : "The email doesn't use the contact's name."
  const ready = !jobActive && !missingColumns.length && chosen.length > 0 && !blank && Boolean(content?.subject)

  return (
    <>
      <div className="scroll-thin grid min-h-0 flex-1 overflow-y-auto lg:grid-cols-2 lg:overflow-hidden">
        <Column step={1} title="Contacts">
          {sourceOpen || !preview ? (
            <div className="mb-4 shrink-0 rounded-md border bg-muted p-4">
              <div className="grid grid-cols-2 gap-3">
                <Field label="Spreadsheet" htmlFor="sheet-file">
                  <Select value={info?.id ?? ''} onValueChange={(value) => void openSpreadsheet(value)} disabled={busy !== null}>
                    <SelectTrigger id="sheet-file" className="w-full bg-background">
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
                    <SelectTrigger id="sheet-tab" className="w-full bg-background">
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
              {linkOpen || files?.length === 0 ? (
                <form onSubmit={openUrl} className="mt-3 flex items-end gap-2">
                  <Field label="Google Sheets link" htmlFor="sheet-url" className="flex-1">
                    <Input
                      id="sheet-url"
                      className="bg-background"
                      placeholder="https://docs.google.com/spreadsheets/d/…"
                      value={url}
                      onChange={(event) => setUrl(event.target.value)}
                    />
                  </Field>
                  <Button type="submit" variant="outline" disabled={!url.trim() || busy !== null}>
                    <Link2 /> Open
                  </Button>
                </form>
              ) : (
                <Button variant="link" size="xs" className="mt-1 px-0" onClick={() => setLinkOpen(true)}>
                  <Link2 /> Paste a link instead
                </Button>
              )}
              <form
                className="mt-3 flex flex-wrap items-end gap-3"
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
                <Button type="submit" className="ml-auto" disabled={!info || busy !== null}>
                  {busy === 'contacts' ? 'Loading…' : 'Load contacts'}
                </Button>
              </form>
              <p className="mt-3 flex items-center gap-1.5 border-t pt-2 text-xs text-muted-foreground">
                <CircleCheck className="size-3.5 text-success" />
                <span className="truncate">Connected as {status.email}</span>
                <Button variant="link" size="xs" onClick={() => void disconnect()}>
                  Disconnect
                </Button>
              </p>
            </div>
          ) : (
            <div className="mb-4 flex shrink-0 items-center gap-3 rounded-md border bg-muted px-3 py-2">
              <FileSpreadsheet className="size-5 shrink-0 text-success" />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium" title={`${preview.data.title} › ${preview.data.worksheet}`}>
                  {preview.data.title} › {preview.data.worksheet}
                </p>
                <p className="text-xs text-muted-foreground">
                  Rows {preview.data.start_row} to {preview.data.end_row}
                </p>
              </div>
              <Button variant="outline" size="sm" onClick={() => setSourceOpen(true)}>
                <Pencil /> Change
              </Button>
            </div>
          )}

          {(signIn.error ?? error) && (
            <div className="mb-4">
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
            </div>
          )}

          {preview ? (
            <>
              <div className="mb-2 flex shrink-0 items-center justify-between gap-3">
                <p className="text-muted-foreground">
                  <b className="font-semibold text-foreground">{chosen.length} selected</b> of {plural(contacts.length, 'contact')}
                </p>
                <Button variant="ghost" size="xs" aria-expanded={mappingOpen} onClick={() => setMappingOpen(!mappingOpen)}>
                  <SlidersHorizontal /> Match columns
                </Button>
              </div>
              {mappingOpen && (
                <div className="mb-3 grid shrink-0 grid-cols-2 gap-3 rounded-md border bg-muted p-3 sm:grid-cols-4">
                  {contactFields.map((field) => (
                    <Field key={field.id} label={field.label} htmlFor={`map-${field.id}`}>
                      <Select
                        value={preview.data.mapping[field.id] === null ? 'none' : String(preview.data.mapping[field.id])}
                        onValueChange={(value) => changeMapping(field.id, value)}
                      >
                        <SelectTrigger id={`map-${field.id}`} size="sm" className="w-full min-w-0 bg-background">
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
              {resends.length > 0 && (
                <div className="mb-3 shrink-0">
                  <Notice tone="warning">
                    <div className="flex items-center gap-3">
                      <span className="min-w-0 flex-1">
                        <b className="font-semibold">
                          {resends.length} of {chosen.length} selected
                        </b>{' '}
                        {resends.length === 1 ? 'was' : 'were'} already emailed and will be emailed again.
                      </span>
                      <Button size="sm" variant="outline" onClick={unselectEmailed}>
                        Unselect {resends.length === 1 ? 'this one' : `these ${resends.length}`}
                      </Button>
                    </div>
                  </Notice>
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
              {contacts.length ? (
                <ContactsTable
                  contacts={contacts}
                  selected={selected}
                  previewRow={previewed}
                  firstName={(contact) => firstNames[nameKey(contact)] ?? contact.first_name}
                  onFirstName={(contact, name) => setFirstNames((names) => ({ ...names, [nameKey(contact)]: name }))}
                  onPreviewRow={setPreviewRow}
                  onToggle={toggle}
                  onToggleAll={toggleAll}
                  onOptOut={(contact, optedOut) => void optOut(contact, optedOut)}
                />
              ) : (
                <Notice>These rows are empty.</Notice>
              )}
            </>
          ) : (
            !error && busy === 'contacts' && <Spinner label="Loading contacts" />
          )}
        </Column>

        <Column step={2} title="Email" className="border-t lg:border-t-0 lg:border-l">
          <EmailPanel
            contacts={reachable}
            previewRow={previewed}
            onPreviewRow={setPreviewRow}
            placeholders={placeholders}
            onChange={changeContent}
            onTemplateSaved={onTemplateSaved}
          />
        </Column>
      </div>

      <footer className="flex items-center justify-end gap-4 border-t bg-muted px-6 py-3">
        <p className="min-w-0 text-right text-muted-foreground">{summary}</p>
        <Button disabled={!ready} onClick={() => setReviewing(true)}>
          Review {chosen.length ? plural(chosen.length, 'email') : 'emails'}
        </Button>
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

const nameKey = (contact: Contact) => `${contact.row}:${contact.email}`

/** Puts the names first in the placeholder menu. */
const rank = (placeholder: string) => (/^first[\s_-]*name$/i.test(placeholder) ? 0 : placeholder === 'Name' ? 1 : 2)

function Column({ step, title, className, children }: { step: number; title: string; className?: string; children: ReactNode }) {
  return (
    <section className={cn('flex min-w-0 flex-col px-6 py-4 lg:min-h-0 lg:overflow-y-auto', className)}>
      <h3 className="mb-3 flex shrink-0 items-center gap-2 font-semibold">
        <span aria-hidden className="flex size-5 items-center justify-center rounded-full bg-primary text-xs text-primary-foreground">
          {step}
        </span>
        {title}
      </h3>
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

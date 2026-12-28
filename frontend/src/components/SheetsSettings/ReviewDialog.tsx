import { ChevronLeft, ChevronRight, FlaskConical, SendHorizontal } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { IconButton, Notice, Spinner } from '@/components/common'
import { EmailFrame } from '@/components/ComposeEditor/EmailFrame'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { api, errorMessage } from '@/services/api'
import type { Contact, EmailContent, Job, RenderedEmail, SheetSource, ValidationResult } from '@/types'
import { duration, plural } from '@/utils/format'

interface Props {
  source: SheetSource
  sheetTitle: string
  content: EmailContent
  contacts: Contact[]
  accountEmail: string
  onClose: () => void
  onStarted: (job: Job) => void
}

/** Steps 7 to 11: preview each personalised email, send a test, then confirm. */
export function ReviewDialog({ source, sheetTitle, content, contacts, accountEmail, onClose, onStarted }: Props) {
  const [index, setIndex] = useState(0)
  const [rendered, setRendered] = useState<RenderedEmail | null>(null)
  const [validation, setValidation] = useState<ValidationResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState<'test' | 'send' | null>(null)
  // One ID per review, so a repeated click or retry can never start a second send.
  const requestId = useRef(crypto.randomUUID())
  const contact = contacts[index]
  const [rows] = useState(() =>
    contacts.map((item) => ({
      row: item.row,
      email: item.email,
      resend: item.eligibility === 'already_sent',
      first_name: item.first_name,
    })),
  )
  const resends = rows.filter((row) => row.resend).length

  useEffect(() => {
    api.sheets
      .validate(source, content, rows)
      .then(setValidation)
      .catch((failure) => setError(errorMessage(failure)))
  }, [source, content, rows])

  useEffect(() => {
    let active = true
    api.email
      .preview(content, contact.values)
      .then((result) => active && setRendered(result))
      .catch((failure) => active && setError(errorMessage(failure)))
    return () => {
      active = false
    }
  }, [content, contact])

  const sendTest = async () => {
    setBusy('test')
    try {
      await api.email.test(accountEmail, content, contact.values)
      toast.success(`Test email sent to ${accountEmail}`)
    } catch (failure) {
      toast.error(errorMessage(failure))
    } finally {
      setBusy(null)
    }
  }

  const start = async () => {
    setBusy('send')
    try {
      onStarted(await api.email.send(requestId.current, source, content, rows))
    } catch (failure) {
      setError(errorMessage(failure))
      setConfirming(false)
      setBusy(null)
    }
  }

  const unknown = validation?.unknown_placeholders ?? []
  const empty = Object.entries(validation?.empty_placeholders ?? {})
  const blocked = !validation || validation.eligible === 0 || unknown.length > 0
  const count = validation?.eligible ?? 0

  return (
    <Dialog open onOpenChange={(open) => !open && busy !== 'send' && onClose()}>
      <DialogContent className="flex h-[86vh] flex-col sm:max-w-3xl">
        {confirming ? (
          <>
            <DialogHeader>
              <DialogTitle>Send {plural(count, 'email')} now?</DialogTitle>
              <DialogDescription>Each contact gets their own message. This can't be undone.</DialogDescription>
            </DialogHeader>
            <dl className="grid grid-cols-[120px_1fr] gap-x-4 gap-y-3 py-2 [&>dd]:break-words [&>dt]:text-muted-foreground">
              <dt>From</dt>
              <dd>{accountEmail}</dd>
              <dt>Subject</dt>
              <dd>{content.subject}</dd>
              <dt>Contacts</dt>
              <dd>
                {plural(count, 'contact')} in {sheetTitle}, rows {rows[0].row} to {rows[rows.length - 1].row}
              </dd>
              <dt>Pace</dt>
              <dd>
                One every {duration(validation!.interval_seconds)}, about{' '}
                {duration(Math.max(1, (count - 1) * validation!.interval_seconds))} in total
              </dd>
              <dt>Sheet</dt>
              <dd>The Status cell is updated after each email is accepted. Notes already there are kept.</dd>
            </dl>
            <div className="grid gap-2">
              {resends > 0 && (
                <Notice tone="warning">{plural(resends, 'contact has', 'contacts have')} already been emailed and will be emailed again.</Notice>
              )}
              {count > validation!.daily_remaining && (
                <Notice tone="warning">
                  Your daily limit has {validation!.daily_remaining} left today. Sending pauses there; resume it tomorrow.
                </Notice>
              )}
            </div>
            <DialogFooter className="mt-auto">
              <Button variant="outline" disabled={busy !== null} onClick={() => setConfirming(false)}>
                Back
              </Button>
              <Button disabled={busy !== null} onClick={() => void start()}>
                <SendHorizontal /> {busy === 'send' ? 'Starting…' : `Send ${plural(count, 'email')}`}
              </Button>
            </DialogFooter>
          </>
        ) : (
          <>
            <DialogHeader>
              <DialogTitle>Review emails</DialogTitle>
              <DialogDescription>This is exactly what each contact will receive.</DialogDescription>
            </DialogHeader>
            {error && <Notice tone="error">{error}</Notice>}
            {unknown.length > 0 && (
              <Notice tone="error">
                No column matches {unknown.map((name) => `{{${name}}}`).join(', ')}. Fix the template, or map the column.
              </Notice>
            )}
            {empty.length > 0 && (
              <Notice tone="warning">
                {empty.map(([name, number]) => `${plural(number, 'contact')} with no ${name}`).join(', ')}. The gap is left
                blank unless the template has a fallback, such as {`{{${empty[0][0]}|your experience}}`}.
              </Notice>
            )}
            {content.html.includes('Your Name') && (
              <Notice tone="warning">The email is still signed "Your Name". Edit the template to use your own.</Notice>
            )}
            <div className="flex items-center gap-1">
              <span className="min-w-0 flex-1 truncate">
                To: <b className="font-semibold">{contact.name}</b> &lt;{contact.email}&gt;
              </span>
              <IconButton label="Previous contact" icon={ChevronLeft} disabled={index === 0} onClick={() => setIndex(index - 1)} />
              <span className="text-muted-foreground tabular-nums">
                {index + 1} of {contacts.length}
              </span>
              <IconButton
                label="Next contact"
                icon={ChevronRight}
                disabled={index === contacts.length - 1}
                onClick={() => setIndex(index + 1)}
              />
            </div>
            {rendered ? <EmailFrame email={rendered} /> : <Spinner label="Preparing preview" className="flex-1" />}
            <DialogFooter>
              <Button variant="outline" className="sm:mr-auto" disabled={busy !== null} onClick={() => void sendTest()}>
                <FlaskConical /> {busy === 'test' ? 'Sending…' : 'Send test to myself'}
              </Button>
              <Button variant="outline" onClick={onClose}>
                Cancel
              </Button>
              <Button disabled={blocked || busy !== null} onClick={() => setConfirming(true)}>
                {validation || error ? 'Continue' : 'Checking contacts…'}
              </Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

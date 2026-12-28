import { EditorContent } from '@tiptap/react'
import { ChevronLeft, ChevronRight, Star } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { IconButton, Notice, Spinner } from '@/components/common'
import { ConfirmDialog, type Confirmation } from '@/components/common/ConfirmDialog'
import { EmailFrame } from '@/components/ComposeEditor/EmailFrame'
import { FormatBar } from '@/components/ComposeEditor/FormatBar'
import { useEmailEditor } from '@/components/ComposeEditor/useEmailEditor'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useDebounced } from '@/hooks/useDebounced'
import { api, errorMessage } from '@/services/api'
import type { Contact, EmailContent, MessageSummary, RenderedEmail } from '@/types'
import { cn } from '@/utils/cn'
import { bodyContent } from '@/utils/html'
import { toFirstName, usesFirstName, usesFullName, withGreeting } from '@/utils/names'

interface Props {
  /** Contacts to preview, the one on show, and the placeholders their sheet offers. */
  contacts: Contact[]
  previewRow: number | null
  onPreviewRow: (row: number) => void
  placeholders: string[] | undefined
  onChange: (content: EmailContent | null, dirty: boolean) => void
  onTemplateSaved: (content: EmailContent) => void
}

/** Chooses, edits and previews the email: the default template, or any saved draft. */
export function EmailPanel({ onChange, onTemplateSaved, ...props }: Props) {
  const [choice, setChoice] = useState('default')
  const [loaded, setLoaded] = useState<{ version: number; content: EmailContent } | null>(null)
  const [dirty, setDirty] = useState(false)
  const [drafts, setDrafts] = useState<MessageSummary[]>([])
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null)

  useEffect(() => {
    api.outlook
      .messages('drafts', '', null)
      .then((page) => setDrafts(page.items))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    let active = true
    setLoaded(null)
    setError(null)
    setDirty(false)
    onChange(null, false)
    const load =
      choice === 'default'
        ? api.email.template()
        : api.outlook.message(choice).then((draft) => ({ subject: draft.subject, html: bodyContent(draft.html) }))
    load
      .then(({ subject, html }) => {
        if (!active) return
        setLoaded({ version: Date.now(), content: { subject, html } })
        onChange({ subject, html }, false)
      })
      .catch((failure) => active && setError(errorMessage(failure)))
    return () => {
      active = false
    }
  }, [choice, attempt, onChange])

  /** Runs an action that replaces the text, asking first if it has unsaved changes. */
  const replaceText = (action: () => void) => {
    if (!dirty) return action()
    setConfirmation({
      title: 'Discard your changes?',
      description: 'The changes to this email are not saved.',
      action: 'Discard',
      destructive: true,
      onConfirm: action,
    })
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="mb-3 flex items-center gap-2">
        <Select value={choice} onValueChange={(value) => replaceText(() => setChoice(value))}>
          <SelectTrigger aria-label="Email to send" className="min-w-0 flex-1">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="default">Default email</SelectItem>
            {drafts.map((draft) => (
              <SelectItem key={draft.id} value={draft.id}>
                Draft: {draft.subject || '(No subject)'}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {dirty && (
          <Button variant="ghost" onClick={() => replaceText(() => setAttempt(attempt + 1))}>
            Discard changes
          </Button>
        )}
      </div>
      {error ? (
        <Notice tone="error">
          <div className="flex items-center gap-3">
            <span className="flex-1">{error}</span>
            <Button size="sm" variant="outline" onClick={() => setAttempt(attempt + 1)}>
              Try again
            </Button>
          </div>
        </Notice>
      ) : loaded ? (
        <Editor
          key={loaded.version}
          initial={loaded.content}
          isDefault={choice === 'default'}
          dirty={dirty}
          onChange={(content) => {
            setDirty(true)
            onChange(content, true)
          }}
          onSaved={(content) => {
            setDirty(false)
            onChange(content, false)
            onTemplateSaved(content)
          }}
          {...props}
        />
      ) : (
        <Spinner label="Loading the email" />
      )}
      <ConfirmDialog confirmation={confirmation} onClose={() => setConfirmation(null)} />
    </div>
  )
}

function Editor({
  initial,
  isDefault,
  dirty,
  contacts,
  previewRow,
  onPreviewRow,
  placeholders,
  onChange,
  onSaved,
}: Omit<Props, 'onChange' | 'onTemplateSaved'> & {
  initial: EmailContent
  isDefault: boolean
  dirty: boolean
  onChange: (content: EmailContent) => void
  onSaved: (content: EmailContent) => void
}) {
  const [view, setView] = useState<'write' | 'preview'>('write')
  const [saving, setSaving] = useState(false)
  // A draft can hold formatting this editor doesn't know, so its text stays as it was until it is edited here.
  const [body, setBody] = useState<string | null>(null)
  const { editor, subject, changeSubject, subjectProps, insertPlaceholder } = useEmailEditor({
    ...initial,
    onEdit: (part) => part === 'body' && setBody(editor.getHTML()),
  })
  const html = body ?? initial.html
  const content = { subject: subject.trim(), html }

  const edited = body !== null || subject !== initial.subject
  useEffect(() => {
    if (edited) onChange({ subject: subject.trim(), html })
    // onChange only stores the content, so a new function isn't a reason to report again.
  }, [edited, subject, html])

  const save = async () => {
    setSaving(true)
    try {
      await api.email.saveTemplate(content)
      toast.success('Saved as the default email')
      onSaved(content)
    } catch (failure) {
      toast.error(errorMessage(failure))
    } finally {
      setSaving(false)
    }
  }

  const useFirstNames = () => {
    if (usesFullName({ subject, html: '' })) changeSubject(toFirstName(subject))
    if (usesFullName({ subject: '', html })) editor.commands.setContent(toFirstName(html), { emitUpdate: true })
  }

  const blank = editor.isEmpty
  const contact = contacts.find((item) => item.row === previewRow) ?? contacts[0] ?? null
  const example = contact?.name || 'Juan Carlos Medina'

  return (
    <>
      <div className="flex min-h-[380px] flex-1 flex-col overflow-hidden rounded-md border">
        <div className="flex h-11 shrink-0 items-center gap-1 border-b bg-muted px-2">
          {(['write', 'preview'] as const).map((id) => (
            <button
              key={id}
              type="button"
              aria-pressed={view === id}
              onClick={() => setView(id)}
              className={cn(
                'h-8 rounded-md px-3 font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring',
                view === id ? 'bg-background text-primary shadow-xs' : 'text-muted-foreground hover:text-foreground',
              )}
            >
              {id === 'write' ? 'Write' : 'Preview'}
            </button>
          ))}
          <Button size="sm" variant="ghost" className="ml-auto" disabled={saving || blank || (isDefault && !dirty)} onClick={() => void save()}>
            <Star className="text-primary" /> {saving ? 'Saving…' : 'Save as default'}
          </Button>
        </div>

        <div className={cn('flex min-h-0 flex-1 flex-col', view === 'preview' && 'hidden')}>
          <div className="flex items-center gap-3 border-b px-4 focus-within:border-primary">
            <label htmlFor="bulk-subject" className="text-muted-foreground">
              Subject
            </label>
            <input
              id="bulk-subject"
              {...subjectProps}
              className="h-10 min-w-0 flex-1 bg-transparent font-semibold outline-none placeholder:font-normal placeholder:text-muted-foreground"
            />
          </div>
          <FormatBar editor={editor} onInsert={insertPlaceholder} placeholders={placeholders} />
          <div
            className="editor scroll-thin min-h-0 flex-1 cursor-text overflow-y-auto px-4 py-3"
            onClick={() => !editor.isFocused && editor.commands.focus()}
          >
            <EditorContent editor={editor} />
          </div>
        </div>
        {view === 'preview' && <Preview content={content} contacts={contacts} contact={contact} onPreviewRow={onPreviewRow} />}
      </div>

      <div className="mt-3 grid gap-2">
        {blank ? (
          <Notice tone="warning">This email has no text yet. Write it above.</Notice>
        ) : usesFullName({ subject, html }) ? (
          <Fix action="Use first name" onFix={useFirstNames}>
            {'{{Name}}'} writes the full name: “{example}”.
          </Fix>
        ) : (
          !usesFirstName({ subject, html }) && (
            <Fix action="Greet by first name" onFix={() => editor.commands.setContent(withGreeting(html), { emitUpdate: true })}>
              This email doesn't use the contact's name.
            </Fix>
          )
        )}
        {dirty && !blank && (
          <p className="text-xs text-muted-foreground">
            Your changes are used for this send. Save as default to keep them for next time.
          </p>
        )}
      </div>
    </>
  )
}

function Fix({ action, onFix, children }: { action: string; onFix: () => void; children: ReactNode }) {
  return (
    <Notice tone="warning">
      <div className="flex items-center gap-3">
        <span className="min-w-0 flex-1">{children}</span>
        <Button size="sm" variant="outline" onClick={onFix}>
          {action}
        </Button>
      </div>
    </Notice>
  )
}

function Preview({
  content,
  contacts,
  contact,
  onPreviewRow,
}: {
  content: EmailContent
  contacts: Contact[]
  contact: Contact | null
  onPreviewRow: (row: number) => void
}) {
  const [rendered, setRendered] = useState<RenderedEmail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const index = contact ? contacts.indexOf(contact) : -1
  // One text for the whole request, so typing a first name asks for one new preview and not one per letter.
  const request = useDebounced(JSON.stringify({ content, values: contact?.values ?? null }), 200)

  useEffect(() => {
    let active = true
    const { content, values } = JSON.parse(request)
    api.email
      .preview(content, values)
      .then((result) => {
        if (!active) return
        setRendered(result)
        setError(null)
      })
      .catch((failure) => active && setError(errorMessage(failure)))
    return () => {
      active = false
    }
  }, [request])

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2 p-3">
      <div className="flex h-8 items-center gap-1">
        <span className="min-w-0 flex-1 truncate">
          {contact ? (
            <>
              To: <b className="font-semibold">{contact.name || contact.email}</b>
            </>
          ) : (
            <span className="text-muted-foreground">Shown with an example contact. Load contacts to see theirs.</span>
          )}
        </span>
        {contact && (
          <>
            <IconButton
              label="Previous contact"
              icon={ChevronLeft}
              disabled={index <= 0}
              onClick={() => onPreviewRow(contacts[index - 1].row)}
            />
            <span className="text-muted-foreground tabular-nums">
              {index + 1} of {contacts.length}
            </span>
            <IconButton
              label="Next contact"
              icon={ChevronRight}
              disabled={index === contacts.length - 1}
              onClick={() => onPreviewRow(contacts[index + 1].row)}
            />
          </>
        )}
      </div>
      {error ? <Notice tone="error">{error}</Notice> : rendered ? <EmailFrame email={rendered} /> : <Spinner label="Preparing preview" />}
    </div>
  )
}

import { Placeholder } from '@tiptap/extensions'
import { EditorContent, useEditor } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import { Eye, FlaskConical, Save, SendHorizontal, Star, X } from 'lucide-react'
import { type FormEvent, useRef, useState } from 'react'
import { toast } from 'sonner'
import { IconButton, Notice } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { api, errorMessage } from '@/services/api'
import type { ComposePayload, ComposeRequest, EmailContent } from '@/types'
import { FormatBar } from './FormatBar'
import { PreviewDialog } from './PreviewDialog'

interface Props {
  request: ComposeRequest
  from: string
  onDirtyChange: (dirty: boolean) => void
  onClose: () => void
  onDraftSaved: () => void
  onSent: () => void
}

const parseRecipients = (text: string) =>
  text
    .split(/[;,\n]+/)
    .map((part) => (part.match(/<([^>]+)>/)?.[1] ?? part).trim())
    .filter(Boolean)

const titles = { new: 'New message', reply: 'Reply', reply_all: 'Reply all', forward: 'Forward' }

export function ComposeEditor({ request, from, onDirtyChange, onClose, onDraftSaved, onSent }: Props) {
  const [to, setTo] = useState(request.to)
  const [subject, setSubject] = useState(request.subject)
  const [busy, setBusy] = useState<'send' | 'draft' | 'template' | 'test' | null>(null)
  const [preview, setPreview] = useState<EmailContent | null>(null)
  const [testOpen, setTestOpen] = useState(false)
  const [testAddress, setTestAddress] = useState(from)
  const draftId = useRef(request.draftId)
  const subjectInput = useRef<HTMLInputElement>(null)
  const lastFocused = useRef<'subject' | 'body'>('body')
  const template = request.kind === 'template'

  const editor = useEditor({
    extensions: [
      StarterKit.configure({ link: { openOnClick: false }, heading: false, codeBlock: false, horizontalRule: false }),
      Placeholder.configure({ placeholder: 'Write your message' }),
    ],
    content: request.html,
    autofocus: request.mode === 'reply' || request.mode === 'reply_all' ? 'start' : false,
    editorProps: { attributes: { role: 'textbox', 'aria-label': 'Message body', 'aria-multiline': 'true' } },
    onUpdate: () => onDirtyChange(true),
    onFocus: () => {
      lastFocused.current = 'body'
    },
  })

  const content = (): EmailContent => ({ subject: subject.trim(), html: editor.getHTML() })
  const payload = (): ComposePayload => ({
    ...content(),
    mode: request.mode,
    source_id: request.sourceId,
    draft_id: draftId.current,
    to: parseRecipients(to),
  })

  const run = async (action: NonNullable<typeof busy>, work: () => Promise<void>) => {
    setBusy(action)
    try {
      await work()
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setBusy(null)
    }
  }

  const send = () =>
    run('send', async () => {
      await api.email.sendMessage(payload())
      toast.success('Message sent')
      onDirtyChange(false)
      onSent()
    })

  const saveDraft = () =>
    run('draft', async () => {
      draftId.current = (await api.email.saveDraft(payload())).id
      toast.success('Draft saved')
      onDirtyChange(false)
      onDraftSaved()
    })

  const saveTemplate = () =>
    run('template', async () => {
      await api.email.saveTemplate(content())
      toast.success('Saved as the default template')
      onDirtyChange(false)
    })

  const sendTest = (event: FormEvent) => {
    event.preventDefault()
    void run('test', async () => {
      await api.email.test(testAddress.trim(), content(), null)
      toast.success(`Test email sent to ${testAddress.trim()}`)
      setTestOpen(false)
    })
  }

  const insertPlaceholder = (placeholder: string) => {
    const input = subjectInput.current
    if (lastFocused.current === 'subject' && input) {
      const start = input.selectionStart ?? subject.length
      const end = input.selectionEnd ?? start
      setSubject(subject.slice(0, start) + placeholder + subject.slice(end))
      onDirtyChange(true)
      requestAnimationFrame(() => {
        input.focus()
        input.setSelectionRange(start + placeholder.length, start + placeholder.length)
      })
    } else {
      editor.chain().focus().insertContent(placeholder).run()
    }
  }

  return (
    <section aria-label={template ? 'Email template' : titles[request.mode]} className="flex h-full flex-col">
      <div className="flex h-12 shrink-0 items-center gap-1 border-b px-3">
        {template ? (
          <Button size="sm" disabled={busy !== null} onClick={() => void saveTemplate()}>
            <Star /> Save as default template
          </Button>
        ) : (
          <Button size="sm" disabled={busy !== null || !to.trim()} onClick={() => void send()}>
            <SendHorizontal /> {busy === 'send' ? 'Sending…' : 'Send'}
          </Button>
        )}
        <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void saveDraft()}>
          <Save className="text-primary" /> Save draft
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setPreview(content())}>
          <Eye className="text-primary" /> Preview
        </Button>
        <Popover open={testOpen} onOpenChange={setTestOpen}>
          <PopoverTrigger asChild>
            <Button size="sm" variant="ghost">
              <FlaskConical className="text-primary" /> Send test email
            </Button>
          </PopoverTrigger>
          <PopoverContent className="w-80 p-3">
            <form onSubmit={sendTest} className="grid gap-2">
              <label htmlFor="test-address" className="font-medium">
                Send a test to
              </label>
              <Input
                id="test-address"
                type="email"
                required
                value={testAddress}
                onChange={(event) => setTestAddress(event.target.value)}
              />
              <p className="text-xs text-muted-foreground">Placeholders are filled with an example contact.</p>
              <Button type="submit" size="sm" disabled={busy !== null}>
                {busy === 'test' ? 'Sending…' : 'Send test'}
              </Button>
            </form>
          </PopoverContent>
        </Popover>
        {template && to.trim() && (
          <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void send()}>
            <SendHorizontal className="text-primary" /> {busy === 'send' ? 'Sending…' : 'Send to this address'}
          </Button>
        )}
        <IconButton label="Close" icon={X} className="ml-auto" onClick={onClose} />
      </div>

      <div className="shrink-0 px-4 pt-1">
        <Row label="From" htmlFor="compose-from">
          <input id="compose-from" readOnly value={from} className="h-9 flex-1 bg-transparent text-muted-foreground outline-none" />
        </Row>
        <Row label="To" htmlFor="compose-to">
          <input
            id="compose-to"
            autoFocus={request.mode === 'forward'}
            value={to}
            placeholder={template ? 'Leave empty: recipients come from Google Sheets' : 'Separate addresses with a semicolon'}
            onChange={(event) => {
              setTo(event.target.value)
              onDirtyChange(true)
            }}
            className="h-9 flex-1 bg-transparent outline-none placeholder:text-muted-foreground"
          />
        </Row>
        <Row label="Subject" htmlFor="compose-subject">
          <input
            id="compose-subject"
            ref={subjectInput}
            value={subject}
            placeholder="Add a subject"
            onFocus={() => {
              lastFocused.current = 'subject'
            }}
            onChange={(event) => {
              setSubject(event.target.value)
              onDirtyChange(true)
            }}
            className="h-9 flex-1 bg-transparent font-semibold outline-none placeholder:font-normal placeholder:text-muted-foreground"
          />
        </Row>
      </div>

      <FormatBar editor={editor} onInsert={insertPlaceholder} />

      <div className="editor scroll-thin min-h-0 flex-1 cursor-text overflow-y-auto px-6 py-4" onClick={() => !editor.isFocused && editor.commands.focus()}>
        <EditorContent editor={editor} />
        {request.sourceLabel && (
          <div className="mt-6">
            <Notice>
              {request.mode === 'forward' ? 'The original message and its attachments are' : 'The original message is'} added
              below your text when you send. {request.sourceLabel}
            </Notice>
          </div>
        )}
      </div>

      {preview && <PreviewDialog content={preview} onClose={() => setPreview(null)} />}
    </section>
  )
}

function Row({ label, htmlFor, children }: { label: string; htmlFor: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center gap-3 border-b focus-within:border-primary">
      <label htmlFor={htmlFor} className="w-14 text-muted-foreground">
        {label}
      </label>
      {children}
    </div>
  )
}

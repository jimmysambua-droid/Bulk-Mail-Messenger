import {
  ArrowLeft,
  Download,
  FilePenLine,
  Forward,
  ImageOff,
  Mail,
  MailOpen,
  Paperclip,
  Reply,
  ReplyAll,
  Trash2,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Avatar, Empty, IconButton, Notice, Spinner } from '@/components/common'
import { Button } from '@/components/ui/button'
import { api, errorMessage } from '@/services/api'
import type { Address, MessageDetail, MessageSummary } from '@/types'
import { fileSize, fullDate } from '@/utils/format'
import { hasRemoteImages, messageDocument } from '@/utils/html'

export type MessageAction = 'reply' | 'reply_all' | 'forward' | 'edit' | 'delete' | 'unread'

interface Props {
  selected: MessageSummary | null
  onAction: (action: MessageAction, message: MessageDetail) => void
  onBack: () => void
}

const formatPeople = (people: Address[]) => people.map((person) => person.name || person.email).join('; ')

export function ReadingPane({ selected, onAction, onBack }: Props) {
  const [message, setMessage] = useState<MessageDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const selectedId = selected?.id ?? null

  useEffect(() => {
    setMessage(null)
    setError(null)
    if (!selectedId) return
    const controller = new AbortController()
    api.outlook
      .message(selectedId, controller.signal)
      .then(setMessage)
      .catch((failure) => !controller.signal.aborted && setError(errorMessage(failure)))
    return () => controller.abort()
  }, [selectedId, attempt])

  if (!selected) {
    return <Empty icon={Mail} title="Select an item to read" />
  }
  if (error) {
    return (
      <div className="grid max-w-lg gap-3 p-6">
        <Notice tone="error">{error}</Notice>
        <Button variant="outline" size="sm" className="justify-self-start" onClick={() => setAttempt(attempt + 1)}>
          Try again
        </Button>
      </div>
    )
  }
  if (!message) {
    return (
      <div className="flex h-full items-center justify-center">
        <Spinner label="Opening message" />
      </div>
    )
  }
  return <Message key={message.id} message={message} onAction={(action) => onAction(action, message)} onBack={onBack} />
}

function Message({
  message,
  onAction,
  onBack,
}: {
  message: MessageDetail
  onAction: (action: MessageAction) => void
  onBack: () => void
}) {
  const [showImages, setShowImages] = useState(false)
  const blockedImages = useMemo(() => hasRemoteImages(message.html), [message.html])
  const html = useMemo(() => messageDocument(message.html, showImages), [message.html, showImages])

  return (
    <article className="flex h-full flex-col">
      <div className="flex h-12 shrink-0 items-center gap-1 border-b px-3">
        <IconButton label="Back to list" icon={ArrowLeft} className="md:hidden" onClick={onBack} />
        {message.is_draft ? (
          <Button size="sm" variant="ghost" onClick={() => onAction('edit')}>
            <FilePenLine className="text-primary" /> Edit draft
          </Button>
        ) : (
          <>
            <Button size="sm" variant="ghost" onClick={() => onAction('reply')}>
              <Reply className="text-[#8764b8]" /> Reply
            </Button>
            {message.to.length + message.cc.length > 1 && (
              <Button size="sm" variant="ghost" onClick={() => onAction('reply_all')}>
                <ReplyAll className="text-[#8764b8]" /> Reply all
              </Button>
            )}
            <Button size="sm" variant="ghost" onClick={() => onAction('forward')}>
              <Forward className="text-primary" /> Forward
            </Button>
          </>
        )}
        <span className="ml-auto flex gap-1">
          {!message.is_draft && <IconButton label="Mark as unread" icon={MailOpen} onClick={() => onAction('unread')} />}
          <IconButton label="Delete" icon={Trash2} onClick={() => onAction('delete')} />
        </span>
      </div>

      <header className="shrink-0 px-6 pt-5 pb-3">
        <h2 className="mb-4 text-xl leading-7 font-semibold break-words">{message.subject || '(No subject)'}</h2>
        <div className="flex items-start gap-3">
          <Avatar name={message.sender.name} email={message.sender.email} className="size-10 text-sm" />
          <div className="min-w-0 flex-1">
            <p className="break-words">
              <span className="font-semibold">{message.sender.name || message.sender.email || 'You'}</span>{' '}
              {message.sender.name && <span className="text-muted-foreground">&lt;{message.sender.email}&gt;</span>}
            </p>
            <p className="break-words text-muted-foreground" title={message.to.map((person) => person.email).join('; ')}>
              To: {formatPeople(message.to) || 'No recipient'}
            </p>
            {message.cc.length > 0 && <p className="break-words text-muted-foreground">Cc: {formatPeople(message.cc)}</p>}
          </div>
          <time dateTime={message.date} className="shrink-0 text-xs leading-5 text-muted-foreground">
            {fullDate(message.date)}
          </time>
        </div>
        {message.attachments.length > 0 && (
          <ul aria-label="Attachments" className="mt-4 flex flex-wrap gap-2">
            {message.attachments.map((attachment) => (
              <li key={attachment.id}>
                <a
                  href={api.outlook.attachmentUrl(message.id, attachment.id)}
                  download={attachment.name}
                  className="group flex max-w-64 items-center gap-2 rounded-md border px-3 py-1.5 outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <Paperclip className="size-4 shrink-0 text-muted-foreground" />
                  <span className="min-w-0">
                    <span className="block truncate">{attachment.name}</span>
                    <span className="block text-xs text-muted-foreground">{fileSize(attachment.size)}</span>
                  </span>
                  <Download className="size-4 shrink-0 text-muted-foreground group-hover:text-primary" />
                </a>
              </li>
            ))}
          </ul>
        )}
        {blockedImages && !showImages && (
          <div className="mt-4 flex items-center gap-2 rounded-md bg-muted px-3 py-1.5 text-muted-foreground">
            <ImageOff className="size-4 shrink-0" />
            <span className="flex-1">Pictures were blocked to protect your privacy.</span>
            <Button variant="link" size="xs" onClick={() => setShowImages(true)}>
              Show pictures
            </Button>
          </div>
        )}
      </header>

      <iframe
        title="Message body"
        sandbox="allow-popups allow-popups-to-escape-sandbox"
        referrerPolicy="no-referrer"
        srcDoc={html}
        className="min-h-0 w-full flex-1"
      />
    </article>
  )
}

import { MailOpen, Paperclip, RefreshCw, SearchX } from 'lucide-react'
import { Fragment, useEffect, useRef } from 'react'
import { Avatar, Empty, IconButton, Notice, Spinner } from '@/components/common'
import { Button } from '@/components/ui/button'
import type { useMessages } from '@/hooks/useMessages'
import type { FolderId, MessageSummary } from '@/types'
import { cn } from '@/utils/cn'
import { dateGroup, listDate } from '@/utils/format'

interface Props {
  title: string
  folder: FolderId
  query: string
  messages: ReturnType<typeof useMessages>
  selectedId: string | null
  onSelect: (message: MessageSummary) => void
  onRefresh: () => void
  /** Missing when the account can't be reconnected in place. */
  onReconnect?: () => void
}

export function MailList({ title, folder, query, messages, selectedId, onSelect, onRefresh, onReconnect }: Props) {
  const { items, status, error, hasMore, loadingMore, loadMore } = messages
  const sentinel = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!sentinel.current || !hasMore || error) return
    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && void loadMore(), { rootMargin: '300px' })
    observer.observe(sentinel.current)
    return () => observer.disconnect()
  }, [hasMore, error, loadMore])

  return (
    <section aria-label={title} className="flex h-full min-w-0 flex-col">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b pr-2 pl-4">
        <h2 className="truncate text-base font-semibold">{query ? `Results in ${title}` : title}</h2>
        {folder === 'inbox' && !query && (
          <span className="mt-0.5 border-b-2 border-primary px-0.5 text-xs font-semibold text-primary">Focused</span>
        )}
        <IconButton
          label="Refresh"
          icon={RefreshCw}
          className={cn('ml-auto text-muted-foreground', messages.refreshing && '[&_svg]:animate-spin')}
          disabled={messages.refreshing}
          onClick={onRefresh}
        />
      </div>

      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        {status === 'loading' ? (
          <ListSkeleton />
        ) : status === 'error' ? (
          <div className="grid gap-3 p-4">
            <Notice tone="error">{error}</Notice>
            <div className="flex gap-2">
              {messages.signInNeeded && onReconnect && (
                <Button size="sm" onClick={onReconnect}>
                  Reconnect
                </Button>
              )}
              <Button variant="outline" size="sm" onClick={onRefresh}>
                Try again
              </Button>
            </div>
          </div>
        ) : items.length === 0 && !hasMore ? (
          query ? (
            <Empty icon={SearchX} title="No matches">
              Nothing in {title} matches “{query}”.
            </Empty>
          ) : (
            <Empty icon={MailOpen} title="Nothing here">
              {title} is empty.
            </Empty>
          )
        ) : (
          <ul>
            {items.map((message, index) => {
              const group = dateGroup(message.date)
              const newGroup = index === 0 || dateGroup(items[index - 1].date) !== group
              return (
                <Fragment key={message.id}>
                  {newGroup && (
                    <li className="px-4 pt-3 pb-1 text-xs font-semibold text-muted-foreground" role="presentation">
                      {group}
                    </li>
                  )}
                  <li>
                    <MessageRow
                      message={message}
                      showRecipient={folder === 'sent' || folder === 'drafts'}
                      selected={message.id === selectedId}
                      onSelect={() => onSelect(message)}
                    />
                  </li>
                </Fragment>
              )
            })}
          </ul>
        )}
        {status === 'ready' && error && (
          <div className="p-3">
            <Notice tone="error">{error}</Notice>
          </div>
        )}
        <div ref={sentinel} className="flex h-10 items-center justify-center">
          {loadingMore && <Spinner label="Loading more" />}
        </div>
      </div>
    </section>
  )
}

function MessageRow({
  message,
  showRecipient,
  selected,
  onSelect,
}: {
  message: MessageSummary
  showRecipient: boolean
  selected: boolean
  onSelect: () => void
}) {
  const person = showRecipient ? message.to[0] : message.sender
  const name = person?.name || person?.email || (showRecipient ? 'No recipient' : 'Unknown sender')
  const unread = !message.is_read && !message.is_draft
  return (
    <button
      type="button"
      aria-current={selected}
      onClick={onSelect}
      className={cn(
        'relative flex w-full gap-3 border-b border-[#efefef] py-2.5 pr-3 pl-4 text-left transition-colors outline-none hover:bg-[#f5f5f5] focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset',
        selected && 'bg-selected hover:bg-selected',
      )}
    >
      {unread && <span className="absolute inset-y-0 left-0 w-[3px] bg-primary" />}
      <Avatar name={person?.name ?? ''} email={person?.email ?? '?'} />
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2">
          <span className={cn('flex-1 truncate', unread && 'font-semibold')}>
            {message.is_draft && <span className="text-destructive">[Draft] </span>}
            {name}
          </span>
          {message.has_attachments && <Paperclip className="size-3.5 shrink-0 text-muted-foreground" aria-label="Has attachments" />}
          {unread && <span className="sr-only">Unread</span>}
        </span>
        <span className="flex items-baseline gap-2">
          <span className={cn('flex-1 truncate', unread && 'font-semibold text-primary')}>{message.subject || '(No subject)'}</span>
          <time dateTime={message.date} className={cn('shrink-0 text-xs text-muted-foreground', unread && 'font-semibold text-primary')}>
            {listDate(message.date)}
          </time>
        </span>
        <span className="block truncate text-muted-foreground">{message.preview || ' '}</span>
      </span>
    </button>
  )
}

function ListSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading messages" className="grid gap-5 p-4">
      {Array.from({ length: 7 }, (_, index) => (
        <div key={index} className="flex animate-pulse gap-3">
          <span className="size-8 rounded-full bg-secondary" />
          <span className="grid flex-1 gap-2">
            <span className="h-3 w-2/5 rounded bg-secondary" />
            <span className="h-3 w-4/5 rounded bg-secondary" />
          </span>
        </div>
      ))}
    </div>
  )
}

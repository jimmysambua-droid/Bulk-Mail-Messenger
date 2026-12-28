import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { ConfirmDialog, type Confirmation } from '@/components/common/ConfirmDialog'
import { ComposeEditor } from '@/components/ComposeEditor'
import { MailList } from '@/components/MailList'
import { type MessageAction, ReadingPane } from '@/components/ReadingPane'
import { JobDialog, SendingBar } from '@/components/SendingProgress'
import { SettingsDialog } from '@/components/Settings'
import { SheetsSettings } from '@/components/SheetsSettings'
import { folderName, Sidebar } from '@/components/Sidebar'
import { TopToolbar } from '@/components/TopToolbar'
import { useDebounced } from '@/hooks/useDebounced'
import { useJob } from '@/hooks/useJob'
import { useMessages } from '@/hooks/useMessages'
import { useSignIn } from '@/hooks/useSignIn'
import { api, errorMessage } from '@/services/api'
import type { ComposeRequest, EmailContent, Folder, FolderId, MessageDetail, MessageSummary, OutlookStatus } from '@/types'
import { cn } from '@/utils/cn'
import { fullDate } from '@/utils/format'
import { bodyContent } from '@/utils/html'

type Panel = 'sheets' | 'settings' | 'job' | null

function withPrefix(prefix: string, subject: string): string {
  return subject.toLowerCase().startsWith(prefix.toLowerCase()) ? subject : `${prefix} ${subject}`
}

export function MailPage({ account, onAccountChange }: { account: OutlookStatus; onAccountChange: () => void }) {
  const [folder, setFolder] = useState<FolderId>('inbox')
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState<MessageSummary | null>(null)
  const [compose, setCompose] = useState<{ key: number; request: ComposeRequest } | null>(null)
  const [dirty, setDirty] = useState(false)
  const [panel, setPanel] = useState<Panel>(null)
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null)
  const [counts, setCounts] = useState<Folder[]>([])
  const [job, setJob] = useJob()
  const [dismissedJob, setDismissedJob] = useState<string | null>(null)

  const search = useDebounced(query.trim(), 350)
  const messages = useMessages(folder, search)
  const reconnect = useSignIn('microsoft', () => {
    toast.success('Account reconnected')
    refresh()
    onAccountChange()
  })
  useEffect(() => {
    if (reconnect.error) toast.error(reconnect.error)
  }, [reconnect.error])

  const loadCounts = useCallback(() => {
    api.outlook
      .folders()
      .then((result) => setCounts(result.items))
      .catch(() => undefined)
  }, [])
  useEffect(() => {
    loadCounts()
    const timer = setInterval(() => !document.hidden && loadCounts(), 60_000)
    return () => clearInterval(timer)
  }, [loadCounts])

  const refresh = useCallback(() => {
    loadCounts()
    void messages.refresh()
  }, [loadCounts, messages.refresh])

  // Sent Items follows a bulk send as it progresses.
  const sent = job?.sent ?? 0
  useEffect(() => {
    if (sent && folder === 'sent') void messages.refresh()
  }, [sent, folder, messages.refresh])

  /** Runs an action that would replace the open draft, asking first if it has unsaved changes. */
  const leaveDraft = (action: () => void) => {
    const leave = () => {
      setDirty(false)
      setCompose(null)
      action()
    }
    if (!compose || !dirty) return leave()
    setConfirmation({
      title: 'Discard your changes?',
      description: 'This email has changes that are not saved.',
      action: 'Discard',
      destructive: true,
      onConfirm: leave,
    })
  }
  const openCompose = (request: ComposeRequest) =>
    leaveDraft(() => setCompose((previous) => ({ key: (previous?.key ?? 0) + Date.now(), request })))

  const selectFolder = (next: FolderId) =>
    leaveDraft(() => {
      setFolder(next)
      setSelected(null)
    })

  const selectMessage = (message: MessageSummary) =>
    leaveDraft(() => {
      setSelected(message)
      if (message.is_read || message.is_draft) return
      messages.update(message.id, { is_read: true })
      api.outlook
        .setRead(message.id, true)
        .then(loadCounts)
        .catch(() => messages.update(message.id, { is_read: false }))
    })

  const openTemplate = async () => {
    try {
      const template = await api.email.template()
      setPanel(null)
      openCompose({
        kind: 'template',
        mode: 'new',
        to: '',
        subject: template.subject,
        html: template.html,
        draftId: null,
        sourceId: null,
        sourceLabel: null,
      })
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  /** The default template changed in the Sheets panel, so an untouched copy open here is out of date. */
  const templateSaved = ({ subject, html }: EmailContent) => {
    if (dirty) return
    setCompose((open) => (open?.request.kind === 'template' ? { key: open.key + 1, request: { ...open.request, subject, html } } : open))
  }

  const remove = async (message: MessageDetail, permanent: boolean) => {
    try {
      await api.outlook.remove(message.id, permanent)
      messages.remove(message.id)
      setSelected(null)
      loadCounts()
      toast.success(permanent ? 'Message permanently deleted' : 'Moved to Deleted Items')
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  const act = (action: MessageAction, message: MessageDetail) => {
    const others = [...message.to, ...message.cc]
      .map((person) => person.email)
      .filter((email) => email.toLowerCase() !== account.email?.toLowerCase())
    const base = { kind: 'message' as const, html: '', draftId: null, sourceId: message.id }
    const sourceLabel = `${message.sender.name || message.sender.email}, ${fullDate(message.date)}.`
    switch (action) {
      case 'reply':
        return openCompose({ ...base, sourceLabel, mode: 'reply', to: message.sender.email, subject: withPrefix('Re:', message.subject) })
      case 'reply_all':
        return openCompose({
          ...base,
          sourceLabel,
          mode: 'reply_all',
          to: [...new Set([message.sender.email, ...others])].join('; '),
          subject: withPrefix('Re:', message.subject),
        })
      case 'forward':
        return openCompose({ ...base, sourceLabel, mode: 'forward', to: '', subject: withPrefix('Fw:', message.subject) })
      case 'edit':
        return openCompose({
          kind: 'message',
          mode: 'new',
          to: message.to.map((person) => person.email).join('; '),
          subject: message.subject,
          html: bodyContent(message.html),
          draftId: message.id,
          sourceId: null,
          sourceLabel: null,
        })
      case 'unread':
        messages.update(message.id, { is_read: false })
        setSelected(null)
        return void api.outlook
          .setRead(message.id, false)
          .then(loadCounts)
          .catch((error) => toast.error(errorMessage(error)))
      case 'delete':
        if (folder !== 'deleted') return void remove(message, false)
        return setConfirmation({
          title: 'Delete permanently?',
          description: "This message can't be recovered.",
          action: 'Delete',
          destructive: true,
          onConfirm: () => void remove(message, true),
        })
    }
  }

  const disconnect = () =>
    setConfirmation({
      title: 'Disconnect this account?',
      description: `${account.email} will be signed out here. Your mail and sending history are kept.`,
      action: 'Disconnect',
      onConfirm: () =>
        void api.outlook
          .disconnect()
          .then(onAccountChange)
          .catch((error) => toast.error(errorMessage(error))),
    })

  const jobActive = job?.status === 'running' || job?.status === 'paused'
  const showBar = job && (jobActive || job.id !== dismissedJob)
  const paneOpen = compose !== null || selected !== null

  return (
    <div className="flex h-full flex-col">
      <TopToolbar
        account={account}
        query={query}
        onQueryChange={(value) => {
          setQuery(value)
          if (!compose) setSelected(null)
        }}
        onDraft={() => void openTemplate()}
        onSheets={() => setPanel('sheets')}
        onSettings={() => setPanel('settings')}
        onReconnect={() => void reconnect.start(account.email ?? '')}
        onDisconnect={disconnect}
      />

      <div className="flex min-h-0 flex-1">
        <Sidebar counts={counts} selected={folder} onSelect={selectFolder} />
        <div className={cn('w-[360px] shrink-0 border-r bg-background max-lg:w-[300px] max-md:w-auto max-md:min-w-0 max-md:flex-1', paneOpen && 'max-md:hidden')}>
          <MailList
            title={folderName(folder)}
            folder={folder}
            query={search}
            messages={messages}
            selectedId={selected?.id ?? null}
            onSelect={selectMessage}
            onRefresh={refresh}
            onReconnect={account.method === 'oauth' ? () => void reconnect.start(account.email ?? '') : undefined}
          />
        </div>
        <main className={cn('min-w-0 flex-1 bg-background', !paneOpen && 'max-md:hidden')}>
          {compose ? (
            <ComposeEditor
              key={compose.key}
              request={compose.request}
              from={account.email ?? ''}
              onDirtyChange={setDirty}
              onClose={() => leaveDraft(() => undefined)}
              onDraftSaved={() => {
                loadCounts()
                if (folder === 'drafts') void messages.refresh()
              }}
              onSent={() => {
                setCompose(null)
                refresh()
              }}
            />
          ) : (
            <ReadingPane selected={selected} onAction={act} onBack={() => setSelected(null)} />
          )}
        </main>
      </div>

      {showBar && <SendingBar job={job} onOpen={() => setPanel('job')} onDismiss={() => setDismissedJob(job.id)} onChange={setJob} />}

      {panel === 'sheets' && (
        <SheetsSettings
          accountEmail={account.email ?? ''}
          jobActive={jobActive}
          onClose={() => setPanel(null)}
          onTemplateSaved={templateSaved}
          onStarted={(started) => {
            setJob(started)
            setPanel(null)
          }}
        />
      )}
      {panel === 'settings' && (
        <SettingsDialog
          account={account}
          onClose={() => setPanel(null)}
          onReconnect={() => void reconnect.start(account.email ?? '')}
          onDisconnect={disconnect}
          onEditTemplate={() => void openTemplate()}
        />
      )}
      {panel === 'job' && job && <JobDialog job={job} onClose={() => setPanel(null)} onChange={setJob} />}
      <ConfirmDialog confirmation={confirmation} onClose={() => setConfirmation(null)} />
    </div>
  )
}

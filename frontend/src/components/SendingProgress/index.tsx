import { CircleAlert, CircleCheck, CirclePause, CircleStop, Pause, Play, Square, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { IconButton, Notice, Spinner } from '@/components/common'
import { ConfirmDialog } from '@/components/common/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Progress } from '@/components/ui/progress'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { api, errorMessage } from '@/services/api'
import type { Job, JobDetail, JobItem } from '@/types'
import { cn } from '@/utils/cn'
import { clockTime, duration, fullDate, plural } from '@/utils/format'

const isActive = (job: Job) => job.status === 'running' || job.status === 'paused'
const percent = (job: Job) => (job.total ? ((job.total - job.remaining) / job.total) * 100 : 0)

function headline(job: Job): string {
  if (job.status === 'running') {
    if (job.current) return `Sending to ${job.current.name || job.current.email}`
    return job.next_send_at ? `Next email at ${clockTime(job.next_send_at)}` : 'Starting'
  }
  if (job.status === 'paused') return job.message ?? 'Sending is paused'
  if (job.status === 'stopped') return `Stopped after ${plural(job.sent, 'email')}`
  return job.failed || job.uncertain ? 'Finished with problems' : 'All emails sent'
}

/** Slim bar along the bottom of the window while there is a send to follow. */
export function SendingBar({
  job,
  onOpen,
  onDismiss,
  onChange,
}: {
  job: Job
  onOpen: () => void
  onDismiss: () => void
  onChange: (job: Job) => void
}) {
  const attention = job.uncertain + job.failed + job.sheet_failed > 0
  return (
    <section aria-label="Sending progress" className="flex h-12 shrink-0 items-center gap-4 border-t bg-background px-4">
      <StateIcon job={job} attention={attention} />
      <span className="max-w-[40%] truncate" title={headline(job)} aria-live="polite">
        {headline(job)}
      </span>
      <Progress value={percent(job)} aria-label="Progress" className="h-1.5 max-w-64 min-w-16 flex-1 max-md:hidden" />
      <Counts job={job} className="max-lg:hidden" />
      <span className="ml-auto flex shrink-0 items-center gap-1">
        <JobControls job={job} onChange={onChange} />
        <Button variant="ghost" size="sm" onClick={onOpen}>
          Details
        </Button>
        {!isActive(job) && <IconButton label="Hide" icon={X} onClick={onDismiss} />}
      </span>
    </section>
  )
}

function StateIcon({ job, attention }: { job: Job; attention: boolean }) {
  if (job.status === 'running') return <Spinner />
  if (job.status === 'paused') return <CirclePause className="size-4 shrink-0 text-warning" />
  if (job.status === 'stopped') return <CircleStop className="size-4 shrink-0 text-muted-foreground" />
  return attention ? (
    <CircleAlert className="size-4 shrink-0 text-warning" />
  ) : (
    <CircleCheck className="size-4 shrink-0 text-success" />
  )
}

function Counts({ job, className }: { job: Job; className?: string }) {
  return (
    <span className={cn('flex gap-4 whitespace-nowrap text-muted-foreground tabular-nums', className)}>
      <span>
        <b className="font-semibold text-success">{job.sent}</b> sent
      </span>
      <span>
        <b className={cn('font-semibold', job.failed > 0 && 'text-destructive')}>{job.failed}</b> failed
      </span>
      {job.uncertain > 0 && (
        <span>
          <b className="font-semibold text-warning">{job.uncertain}</b> to check
        </span>
      )}
      <span>
        <b className="font-semibold text-foreground">{job.remaining}</b> remaining
      </span>
    </span>
  )
}

function JobControls({ job, onChange }: { job: Job; onChange: (job: Job) => void }) {
  const [busy, setBusy] = useState(false)
  const [confirmStop, setConfirmStop] = useState(false)
  if (!isActive(job)) return null

  const run = async (action: (id: string) => Promise<Job>) => {
    setBusy(true)
    try {
      onChange(await action(job.id))
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      {job.status === 'running' ? (
        <Button size="sm" variant="outline" disabled={busy} onClick={() => void run(api.email.pause)}>
          <Pause /> Pause
        </Button>
      ) : (
        <Button size="sm" disabled={busy} onClick={() => void run(api.email.resume)}>
          <Play /> Resume
        </Button>
      )}
      <Button size="sm" variant="outline" disabled={busy} onClick={() => setConfirmStop(true)}>
        <Square /> Stop
      </Button>
      <ConfirmDialog
        confirmation={
          confirmStop
            ? {
                title: 'Stop sending?',
                description: `${plural(job.remaining, 'contact')} won't be emailed. You can load them again later; anyone already emailed is skipped.`,
                action: 'Stop sending',
                destructive: true,
                onConfirm: () => void run(api.email.stop),
              }
            : null
        }
        onClose={() => setConfirmStop(false)}
      />
    </>
  )
}

export function JobDialog({ job: live, onClose, onChange }: { job: Job; onClose: () => void; onChange: (job: Job) => void }) {
  const [jobs, setJobs] = useState<Job[]>([])
  const [jobId, setJobId] = useState(live.id)
  const [detail, setDetail] = useState<JobDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      setDetail(await api.email.job(jobId))
      setError(null)
    } catch (failure) {
      setError(errorMessage(failure))
    }
  }, [jobId])

  // `live` changes with every progress event, which keeps the table current.
  useEffect(() => void load(), [load, live])
  useEffect(() => {
    api.email.jobs().then((result) => setJobs(result.items)).catch(() => undefined)
  }, [live.id])

  const run = async (action: () => Promise<Job>) => {
    setBusy(true)
    try {
      const next = await action()
      if (next.id === live.id) onChange(next)
      await load()
    } catch (failure) {
      toast.error(errorMessage(failure))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="flex max-h-[86vh] flex-col sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle>Sending history</DialogTitle>
          <DialogDescription>Every recipient, with the result from the mail service and the sheet.</DialogDescription>
        </DialogHeader>
        {jobs.length > 1 && (
          <Select value={jobId} onValueChange={setJobId}>
            <SelectTrigger aria-label="Choose a send" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {jobs.map((job) => (
                <SelectItem key={job.id} value={job.id}>
                  {fullDate(job.created_at)}: {job.subject} ({job.sent} of {job.total} sent)
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
        {error ? (
          <Notice tone="error">{error}</Notice>
        ) : !detail ? (
          <Spinner label="Loading" />
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <div className="min-w-0">
                <p className="truncate font-semibold">{detail.subject}</p>
                <p className="truncate text-muted-foreground">
                  {detail.spreadsheet_title} › {detail.worksheet} · from {detail.account_email} · every {duration(detail.interval_seconds)}
                </p>
              </div>
              <span className="ml-auto flex gap-1">{detail.id === live.id && <JobControls job={detail} onChange={onChange} />}</span>
            </div>
            <Progress value={percent(detail)} aria-label="Progress" className="h-1.5 shrink-0" />
            <Counts job={detail} />
            {detail.message && detail.status === 'paused' && <Notice tone="warning">{detail.message}</Notice>}
            {detail.uncertain > 0 && (
              <Notice tone="warning">
                <div className="flex items-center gap-3">
                  <span className="flex-1">
                    The connection dropped while {plural(detail.uncertain, 'email was', 'emails were')} being handed over, so the
                    result isn't known. They won't be sent again on their own.
                  </span>
                  <Button size="sm" variant="outline" disabled={busy} onClick={() => void run(() => api.email.recheck(detail.id))}>
                    Check again
                  </Button>
                </div>
              </Notice>
            )}
            {detail.sheet_failed > 0 && (
              <Notice tone="warning">
                <div className="flex items-center gap-3">
                  <span className="flex-1">
                    {plural(detail.sheet_failed, 'Status cell')} couldn't be updated. The emails were sent and won't be repeated.
                  </span>
                  <Button size="sm" variant="outline" disabled={busy} onClick={() => void run(() => api.email.retrySheet(detail.id))}>
                    Retry sheet
                  </Button>
                </div>
              </Notice>
            )}
            <div className="scroll-thin min-h-0 flex-1 overflow-auto rounded-md border">
              <table className="w-full text-left">
                <thead className="sticky top-0 bg-muted text-xs text-muted-foreground shadow-[inset_0_-1px_0_var(--border)]">
                  <tr className="[&>th]:px-3 [&>th]:py-2 [&>th]:font-medium">
                    <th className="w-12">Row</th>
                    <th>Recipient</th>
                    <th>Email</th>
                    <th>Sheet</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.items.map((item) => (
                    <tr key={item.id} className="border-b border-[#efefef] align-top last:border-0 [&>td]:px-3 [&>td]:py-1.5">
                      <td className="text-muted-foreground tabular-nums">{item.row}</td>
                      <td>
                        {item.name && <span className="block">{item.name}</span>}
                        <span className="text-muted-foreground">{item.email}</span>
                      </td>
                      <td>
                        <SendResult item={item} busy={busy} onResolve={(sent) => void run(() => api.email.resolve(item.id, sent))} />
                      </td>
                      <td>
                        <SheetResult item={item} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

function SendResult({ item, busy, onResolve }: { item: JobItem; busy: boolean; onResolve: (sent: boolean) => void }) {
  switch (item.state) {
    case 'sent':
      return <span className="text-success">Sent{item.sent_at && ` ${fullDate(item.sent_at)}`}</span>
    case 'failed':
      return <span className="text-destructive">Failed: {item.error}</span>
    case 'uncertain':
      return (
        <div className="grid gap-1">
          <span className="text-warning">Not confirmed. Look in Sent Items, then choose:</span>
          <span className="flex gap-2">
            <Button size="xs" variant="outline" disabled={busy} onClick={() => onResolve(true)}>
              It was sent
            </Button>
            <Button size="xs" variant="outline" disabled={busy} onClick={() => onResolve(false)}>
              It wasn't sent
            </Button>
          </span>
        </div>
      )
    case 'cancelled':
      return <span className="text-muted-foreground">Not sent: stopped</span>
    case 'submitting':
      return <Spinner label="Sending" />
    default:
      return <span className="text-muted-foreground">Waiting</span>
  }
}

function SheetResult({ item }: { item: JobItem }) {
  if (item.sheet_state === 'updated') return <span className="text-success">Updated</span>
  if (item.sheet_state === 'pending') return <span className="text-muted-foreground">Updating…</span>
  if (item.sheet_state === 'failed') return <span className="text-destructive">Not updated: {item.sheet_error}</span>
  return <span className="text-muted-foreground">—</span>
}

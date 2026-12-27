import type {
  AppSettings,
  ComposePayload,
  ConnectResult,
  EmailContent,
  EmailTemplate,
  Folder,
  FolderId,
  GoogleStatus,
  Job,
  JobDetail,
  MessageDetail,
  MessagePage,
  OutlookStatus,
  RenderedEmail,
  RowSelection,
  SettingsUpdate,
  SheetPreview,
  SheetSource,
  SpreadsheetFile,
  SpreadsheetInfo,
  ValidationResult,
} from '@/types'

export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public status: number,
  ) {
    super(message)
  }
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong.'
}

/** The account has to be signed in to again before a retry can help. */
export function needsSignIn(error: unknown): boolean {
  return error instanceof ApiError && (error.code === 'sign_in_expired' || error.code === 'not_connected')
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

async function request<T>(method: Method, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      signal,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('offline', "Can't reach the Bulk Mail Messenger service. Check that it's running.", 0)
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.error
    if (!detail && response.status >= 500) {
      throw new ApiError('offline', "Can't reach the Bulk Mail Messenger service. Check that it's running.", 0)
    }
    throw new ApiError(detail?.code ?? 'error', detail?.message ?? `Request failed (${response.status}).`, response.status)
  }
  return data as T
}

const id = encodeURIComponent

export const api = {
  outlook: {
    status: () => request<OutlookStatus>('GET', '/outlook/status'),
    signIn: (email: string) => request<ConnectResult>('POST', '/outlook/connect', { method: 'oauth', email }),
    connectWithPassword: (email: string, password: string) =>
      request<ConnectResult>('POST', '/outlook/connect', { method: 'app_password', email, password }),
    disconnect: () => request<OutlookStatus>('POST', '/outlook/disconnect'),
    folders: () => request<{ items: Folder[] }>('GET', '/outlook/folders'),
    messages: (folder: FolderId, query: string, cursor: string | null, signal?: AbortSignal) => {
      const params = new URLSearchParams({ folder })
      if (query) params.set('q', query)
      if (cursor) params.set('cursor', cursor)
      return request<MessagePage>('GET', `/outlook/messages?${params}`, undefined, signal)
    },
    message: (messageId: string, signal?: AbortSignal) =>
      request<MessageDetail>('GET', `/outlook/messages/${id(messageId)}`, undefined, signal),
    setRead: (messageId: string, isRead: boolean) =>
      request<{ ok: boolean }>('PATCH', `/outlook/messages/${id(messageId)}`, { is_read: isRead }),
    remove: (messageId: string, permanent: boolean) =>
      request<{ ok: boolean }>('DELETE', `/outlook/messages/${id(messageId)}?permanent=${permanent}`),
    attachmentUrl: (messageId: string, attachmentId: string) =>
      `/api/outlook/messages/${id(messageId)}/attachments/${id(attachmentId)}`,
  },
  sheets: {
    status: () => request<GoogleStatus>('GET', '/sheets/status'),
    connect: () => request<ConnectResult>('POST', '/sheets/connect'),
    disconnect: () => request<GoogleStatus>('POST', '/sheets/disconnect'),
    spreadsheets: () => request<{ items: SpreadsheetFile[] }>('GET', '/sheets/spreadsheets'),
    worksheets: (urlOrId: string) =>
      request<SpreadsheetInfo>('GET', `/sheets/worksheets?${new URLSearchParams({ spreadsheet: urlOrId })}`),
    preview: (source: SheetSource) => request<SheetPreview>('POST', '/sheets/preview', source),
    validate: (source: SheetSource, content: EmailContent, rows: RowSelection[]) =>
      request<ValidationResult>('POST', '/sheets/validate', { source, ...content, rows }),
  },
  email: {
    template: () => request<EmailTemplate>('GET', '/email/template'),
    saveTemplate: (content: EmailContent) => request<EmailTemplate>('PUT', '/email/template', content),
    preview: (content: EmailContent, values: Record<string, string> | null) =>
      request<RenderedEmail>('POST', '/email/preview', { ...content, values }),
    test: (to: string, content: EmailContent, values: Record<string, string> | null) =>
      request<{ ok: boolean }>('POST', '/email/test', { to, ...content, values }),
    saveDraft: (payload: ComposePayload) => request<{ id: string }>('POST', '/email/drafts', payload),
    sendMessage: (payload: ComposePayload) => request<{ ok: boolean }>('POST', '/email/message', payload),
    send: (requestId: string, source: SheetSource, content: EmailContent, rows: RowSelection[]) =>
      request<Job>('POST', '/email/send', { request_id: requestId, source, ...content, rows, confirmed: true }),
    optOut: (email: string, optedOut: boolean) =>
      request<{ ok: boolean }>('PUT', '/email/opt-outs', { email, opted_out: optedOut }),
    jobs: () => request<{ items: Job[] }>('GET', '/email/jobs'),
    job: (jobId: string) => request<JobDetail>('GET', `/email/jobs/${jobId}`),
    pause: (jobId: string) => request<Job>('POST', `/email/jobs/${jobId}/pause`),
    resume: (jobId: string) => request<Job>('POST', `/email/jobs/${jobId}/resume`),
    stop: (jobId: string) => request<Job>('POST', `/email/jobs/${jobId}/stop`),
    retrySheet: (jobId: string) => request<Job>('POST', `/email/jobs/${jobId}/retry-sheet`),
    recheck: (jobId: string) => request<Job>('POST', `/email/jobs/${jobId}/recheck`),
    resolve: (itemId: number, sent: boolean) => request<Job>('POST', `/email/items/${itemId}/resolve`, { sent }),
  },
  settings: {
    get: () => request<AppSettings>('GET', '/settings'),
    update: (update: SettingsUpdate) => request<AppSettings>('PUT', '/settings', update),
  },
}

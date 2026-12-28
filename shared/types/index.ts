/** Shapes exchanged between the React app and the Python API. Mirrors backend/app/models. */

export type FolderId = 'inbox' | 'drafts' | 'sent' | 'deleted' | 'junk'
export type ConnectMethod = 'oauth' | 'app_password'

export interface SignInState {
  state: 'idle' | 'waiting' | 'failed'
  error: string | null
}

export interface OutlookStatus {
  connected: boolean
  method: ConnectMethod | null
  email: string | null
  name: string | null
  /** A Microsoft application (client) ID is available, so "Sign in with Microsoft" can start. */
  oauth_configured: boolean
  sign_in: SignInState
}

export interface GoogleStatus {
  connected: boolean
  email: string | null
  oauth_configured: boolean
  sign_in: SignInState
}

/** connect returns a URL to open for OAuth, or the new status for an app password. */
export interface ConnectResult {
  auth_url: string | null
  connected: boolean
}

export interface Folder {
  id: FolderId
  name: string
  unread: number
  total: number
}

export interface Address {
  name: string
  email: string
}

export interface MessageSummary {
  id: string
  subject: string
  sender: Address
  to: Address[]
  preview: string
  date: string
  is_read: boolean
  is_draft: boolean
  has_attachments: boolean
}

export interface Attachment {
  id: string
  name: string
  size: number
  content_type: string
}

export interface MessageDetail extends MessageSummary {
  cc: Address[]
  html: string
  attachments: Attachment[]
}

export interface MessagePage {
  items: MessageSummary[]
  next_cursor: string | null
}

export interface EmailContent {
  subject: string
  html: string
}

export interface EmailTemplate extends EmailContent {
  updated_at: string | null
}

export interface RenderedEmail extends EmailContent {
  /** Placeholders with no matching column. */
  unknown: string[]
  /** Placeholders whose column is empty for this contact. */
  empty: string[]
}

export type ComposeMode = 'new' | 'reply' | 'reply_all' | 'forward'

export interface ComposePayload extends EmailContent {
  mode: ComposeMode
  source_id: string | null
  draft_id: string | null
  to: string[]
}

export type ContactField = 'name' | 'email' | 'phone' | 'linkedin' | 'stack' | 'location' | 'status'

export interface SheetSource {
  spreadsheet_id: string
  sheet_id: number
  header_row: number
  start_row: number
  end_row: number | null
  count: number | null
  /** Manual column choices, by zero-based column index. Fields left out are detected from headers. */
  mapping: Partial<Record<ContactField, number | null>>
}

export interface SpreadsheetFile {
  id: string
  name: string
  modified: string | null
}

export interface Worksheet {
  id: number
  title: string
  row_count: number
}

export interface SpreadsheetInfo {
  id: string
  title: string
  worksheets: Worksheet[]
}

export interface SheetColumn {
  index: number
  letter: string
  header: string
}

export type Eligibility =
  | 'eligible'
  | 'missing_email'
  | 'invalid_email'
  | 'duplicate'
  | 'already_sent'
  | 'opted_out'
  | 'unconfirmed'

export type StatusKind = 'empty' | 'not_contacted' | 'sent' | 'opted_out' | 'note'

export interface Contact {
  row: number
  email: string
  name: string
  /** From the sheet's First Name column, or taken from the full name. Empty when it can't be told. */
  first_name: string
  values: Record<string, string>
  status: string
  status_kind: StatusKind
  eligibility: Eligibility
  reason: string | null
}

export interface SheetPreview {
  title: string
  worksheet: string
  columns: SheetColumn[]
  mapping: Record<ContactField, number | null>
  start_row: number
  end_row: number
  contacts: Contact[]
}

export interface RowSelection {
  row: number
  email: string
  resend: boolean
  /** Replaces the first name taken from the sheet. */
  first_name?: string
}

export interface ValidationResult {
  eligible: number
  skipped: number
  unknown_placeholders: string[]
  /** Placeholder name to the number of selected contacts with no value for it. */
  empty_placeholders: Record<string, number>
  daily_remaining: number
  interval_seconds: number
}

export type JobStatus = 'running' | 'paused' | 'stopped' | 'completed'
export type PauseReason = 'user' | 'restart' | 'daily_limit' | 'account' | 'errors'

export interface Job {
  id: string
  status: JobStatus
  pause_reason: PauseReason | null
  message: string | null
  subject: string
  spreadsheet_title: string
  worksheet: string
  account_email: string
  created_at: string
  finished_at: string | null
  interval_seconds: number
  total: number
  sent: number
  failed: number
  uncertain: number
  cancelled: number
  remaining: number
  current: Address | null
  next_send_at: string | null
  sheet_pending: number
  sheet_failed: number
}

export type SendState =
  | 'pending'
  | 'prepared'
  | 'submitting'
  | 'sent'
  | 'failed'
  | 'uncertain'
  | 'cancelled'

export type SheetState = 'none' | 'pending' | 'updated' | 'failed'

export interface JobItem {
  id: number
  row: number
  email: string
  name: string
  subject: string
  state: SendState
  sent_at: string | null
  error: string | null
  sheet_state: SheetState
  sheet_error: string | null
  provider_message_id: string | null
}

export interface JobDetail extends Job {
  items: JobItem[]
}

export interface AppSettings {
  version: string
  interval_seconds: number
  daily_limit: number
  /** "system" or an IANA name such as "Europe/Warsaw". */
  timezone: string
  system_timezone: string
  microsoft_client_id: string
  microsoft_tenant: string
  google_client_id: string
  google_client_secret_set: boolean
  last_source: SheetSource | null
}

export type SettingsUpdate = Partial<
  Omit<AppSettings, 'version' | 'system_timezone' | 'google_client_secret_set'> & { google_client_secret: string }
>

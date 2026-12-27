export type * from '@shared/types'

/** What the composer is working on. */
export interface ComposeRequest {
  kind: 'template' | 'message'
  mode: import('@shared/types').ComposeMode
  to: string
  subject: string
  html: string
  draftId: string | null
  /** The message being replied to or forwarded. */
  sourceId: string | null
  sourceLabel: string | null
}

declare global {
  interface Window {
    /** Present only in the desktop app (electron/preload.js). */
    bmm?: {
      isDesktop: true
      platform: string
      restartBackend: () => Promise<void>
      onBackendDown: (listener: () => void) => () => void
    }
  }
}

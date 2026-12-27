import type { EmailContent } from '@/types'
import { messageDocument } from '@/utils/html'

export function EmailFrame({ email }: { email: EmailContent }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border">
      <p className="border-b px-6 py-3 text-base font-semibold break-words">{email.subject || '(No subject)'}</p>
      <iframe title="Email preview" sandbox="" srcDoc={messageDocument(email.html, true)} className="mt-3 min-h-0 w-full flex-1" />
    </div>
  )
}

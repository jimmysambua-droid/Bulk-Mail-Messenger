import { useEffect, useState } from 'react'
import { Notice, Spinner } from '@/components/common'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { api, errorMessage } from '@/services/api'
import type { EmailContent, RenderedEmail } from '@/types'
import { EmailFrame } from './EmailFrame'

/** Shows the draft with example contact details filled in. */
export function PreviewDialog({ content, onClose }: { content: EmailContent; onClose: () => void }) {
  const [rendered, setRendered] = useState<RenderedEmail | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.email
      .preview(content, null)
      .then(setRendered)
      .catch((failure) => setError(errorMessage(failure)))
  }, [content])

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="flex h-[80vh] flex-col sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Preview</DialogTitle>
          <DialogDescription>Placeholders are filled with an example contact.</DialogDescription>
        </DialogHeader>
        {error ? (
          <Notice tone="error">{error}</Notice>
        ) : rendered ? (
          <>
            {rendered.unknown.length > 0 && (
              <Notice tone="warning">
                {rendered.unknown.map((name) => `{{${name}}}`).join(', ')} only works if your sheet has a matching column.
              </Notice>
            )}
            <EmailFrame email={rendered} />
          </>
        ) : (
          <Spinner label="Preparing preview" />
        )}
      </DialogContent>
    </Dialog>
  )
}

import { useEffect, useState } from 'react'
import type { Job } from '@/types'

/** The most recent bulk send, updated live over Server-Sent Events. */
export function useJob() {
  const [job, setJob] = useState<Job | null>(null)
  useEffect(() => {
    const events = new EventSource('/api/email/events')
    events.addEventListener('job', (event) => setJob(JSON.parse(event.data)))
    return () => events.close()
  }, [])
  return [job, setJob] as const
}

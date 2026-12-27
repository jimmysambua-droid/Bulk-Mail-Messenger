import type { MessageSummary } from '@/types'

/**
 * Merges a freshly fetched first page into the loaded list.
 *
 * The page is the truth for its own time span, so anything newer than its oldest
 * message that it leaves out was moved or deleted. Older messages stay loaded.
 */
export function mergeFirstPage(
  current: MessageSummary[],
  page: MessageSummary[],
  hasMore: boolean,
): MessageSummary[] {
  if (!hasMore || page.length === 0) return page
  const fresh = new Set(page.map((message) => message.id))
  const oldest = page[page.length - 1].date
  return [...page, ...current.filter((message) => !fresh.has(message.id) && message.date < oldest)]
}

export function appendPage(current: MessageSummary[], page: MessageSummary[]): MessageSummary[] {
  const known = new Set(current.map((message) => message.id))
  return [...current, ...page.filter((message) => !known.has(message.id))]
}

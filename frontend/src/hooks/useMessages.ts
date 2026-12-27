import { useCallback, useEffect, useRef, useState } from 'react'
import { api, errorMessage, needsSignIn } from '@/services/api'
import type { FolderId, MessageSummary } from '@/types'
import { appendPage, mergeFirstPage } from '@/utils/messages'

const REFRESH_INTERVAL = 60_000

interface State {
  key: string
  items: MessageSummary[]
  cursor: string | null
  status: 'loading' | 'ready' | 'error'
  error: string | null
  signInNeeded?: boolean
}

/** Loads a folder a page at a time and keeps the newest page up to date. */
export function useMessages(folder: FolderId, query: string) {
  const key = `${folder}\n${query}`
  const [state, setState] = useState<State>({ key, items: [], cursor: null, status: 'loading', error: null })
  const [loadingMore, setLoadingMore] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const latestKey = useRef(key)
  latestKey.current = key

  const loadFirst = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const page = await api.outlook.messages(folder, query, null, signal)
        if (latestKey.current !== key) return
        setState((previous) => {
          const continuing = previous.key === key && previous.status === 'ready' && previous.items.length > page.items.length
          return {
            key,
            items: continuing ? mergeFirstPage(previous.items, page.items, page.next_cursor !== null) : page.items,
            cursor: continuing && page.next_cursor !== null ? previous.cursor : page.next_cursor,
            status: 'ready',
            error: null,
            signInNeeded: false,
          }
        })
      } catch (error) {
        if (signal?.aborted || latestKey.current !== key) return
        setState((previous) =>
          previous.key === key && previous.status === 'ready'
            ? { ...previous, error: errorMessage(error), signInNeeded: needsSignIn(error) }
            : { key, items: [], cursor: null, status: 'error', error: errorMessage(error), signInNeeded: needsSignIn(error) },
        )
      }
    },
    [folder, query, key],
  )

  useEffect(() => {
    const controller = new AbortController()
    setState({ key, items: [], cursor: null, status: 'loading', error: null })
    void loadFirst(controller.signal)
    return () => controller.abort()
  }, [key, loadFirst])

  const refresh = useCallback(async () => {
    setRefreshing(true)
    await loadFirst()
    setRefreshing(false)
  }, [loadFirst])

  useEffect(() => {
    if (query) return
    const timer = setInterval(() => {
      if (!document.hidden) void loadFirst()
    }, REFRESH_INTERVAL)
    return () => clearInterval(timer)
  }, [loadFirst, query])

  const loadMore = useCallback(async () => {
    if (!state.cursor || loadingMore) return
    setLoadingMore(true)
    try {
      const page = await api.outlook.messages(folder, query, state.cursor)
      if (latestKey.current === key) {
        setState((previous) => ({
          ...previous,
          items: appendPage(previous.items, page.items),
          cursor: page.next_cursor,
          error: null,
        }))
      }
    } catch (error) {
      if (latestKey.current === key) setState((previous) => ({ ...previous, error: errorMessage(error), signInNeeded: needsSignIn(error) }))
    } finally {
      setLoadingMore(false)
    }
  }, [folder, query, key, state.cursor, loadingMore])

  const update = useCallback((messageId: string, change: Partial<MessageSummary>) => {
    setState((previous) => ({
      ...previous,
      items: previous.items.map((message) => (message.id === messageId ? { ...message, ...change } : message)),
    }))
  }, [])

  const remove = useCallback((messageId: string) => {
    setState((previous) => ({ ...previous, items: previous.items.filter((message) => message.id !== messageId) }))
  }, [])

  // While switching folders, never show the previous folder's messages.
  const current: State = state.key === key ? state : { key, items: [], cursor: null, status: 'loading', error: null }
  return { ...current, hasMore: current.cursor !== null, loadingMore, refreshing, refresh, loadMore, update, remove }
}

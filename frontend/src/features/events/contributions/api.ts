import { t } from "@lingui/core/macro";
import { sessionScope, useClearDeniedQuery } from '../../staff/eventProgramme/sessionScope'
import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { memberRequest, staffRequest, StructuredApiError } from '../../../lib/api'
import type { Aggregate, EventScope, Page } from './types'
import { parseAggregate, parsePage } from './types'

export type Surface = 'member' | 'admin'
export function programmeKey(scope: EventScope, surface: Surface) {
  return ['events-programme-c', scope.accountId, scope.makerspaceId, scope.eventId, surface, ...sessionScope()] as const
}
export function basePath(scope: EventScope, surface: Surface) {
  return surface === 'member' ? `/member/makerspaces/${scope.makerspaceId}/events/${scope.eventId}` : `/admin/events/${scope.eventId}`
}
export function requestFor(surface: Surface) { return surface === 'member' ? memberRequest : staffRequest }
export function errorText(error: unknown) {
  if (error instanceof StructuredApiError && error.status === 409 && error.code === 'event_help_unavailable') {
    return t`Mentor help is available while the event is open. Your draft is still here.`
  }
  if (error instanceof StructuredApiError && ['stale_version', 'lease_lost'].includes(error.code ?? '')) {
    return t`This changed in another session. Refresh, review the current state, and try again. Your text is still here.`
  }
  return error instanceof Error ? error.message : t`Could not complete this action. Try again.`
}

export function useVisible() {
  const [visible, setVisible] = useState(document.visibilityState !== 'hidden')
  useEffect(() => {
    const update = () => setVisible(document.visibilityState !== 'hidden')
    document.addEventListener('visibilitychange', update)
    return () => document.removeEventListener('visibilitychange', update)
  }, [])
  return visible
}

/** A staff list may answer `state_counts`: rows per state before its `?state=` filter. */
export type CountedPage<T> = Page<T> & { state_counts?: Record<string, number> }
/** `filters` are extra query parameters (for example `{ state: 'applied' }`); empty values are not sent. */
export function useProgrammeList<T extends Aggregate>(scope: EventScope, surface: Surface, path: string, page = 1, live = false, enabled = true,
  filters: Record<string, string> = {}) {
  const visible = useVisible()
  const filterKey = new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString()
  const key = [...programmeKey(scope, surface), path, page, ...(filterKey ? [filterKey] : [])]
  const query = useQuery({
    queryKey: key, enabled, gcTime: 0,
    queryFn: async () => parsePage(await requestFor(surface)<CountedPage<T>>(`${basePath(scope, surface)}${path}?page=${page}${filterKey ? `&${filterKey}` : ''}`)) as CountedPage<T>,
    refetchInterval: query => live && visible ? Math.min(120_000, 15_000 * 2 ** query.state.fetchFailureCount) : false,
    refetchIntervalInBackground: false, retry: false,
  })
  const denied = useClearDeniedQuery(query.error, key)
  return { ...query, data: denied ? undefined : query.data }
}

export function useProgrammeDetail<T extends Aggregate>(scope: EventScope, surface: Surface, path: string, enabled = true, live = false) {
  const visible = useVisible()
  const query = useQuery({ queryKey: [...programmeKey(scope, surface), path], enabled, retry: false, gcTime: 0,
    refetchInterval: query => live && visible ? Math.min(120_000, 15_000 * 2 ** query.state.fetchFailureCount) : false,
    refetchIntervalInBackground: false,
    queryFn: async () => parseAggregate(await requestFor(surface)<T>(`${basePath(scope, surface)}${path}`)) })
  const denied = useClearDeniedQuery(query.error, [...programmeKey(scope, surface), path])
  return { ...query, data: denied ? undefined : query.data }
}

export interface CommandInput { path: string; version: number; fields?: Record<string, unknown>; method?: 'POST' | 'PATCH' | 'DELETE' }
export function useProgrammeCommand(scope: EventScope, surface: Surface) {
  const cache = useQueryClient()
  const last = useRef<{ identity: string; operation: string } | null>(null)
  return useMutation({ retry: false,
    mutationFn: async ({ path, version, fields = {}, method = 'POST' }: CommandInput) => {
      const identity = JSON.stringify([programmeKey(scope, surface), path, version, fields, method])
      if (last.current?.identity !== identity) last.current = { identity, operation: crypto.randomUUID() }
      const operation = last.current.operation
      return requestFor(surface)<Aggregate>(`${basePath(scope, surface)}${path}`, {
        method, headers: { 'Idempotency-Key': operation },
        body: method === 'DELETE' ? undefined : JSON.stringify({ ...fields, operation_id: operation, expected_version: version }),
      })
    },
    onSuccess: async () => {
      last.current = null
      await Promise.all([cache.invalidateQueries({ queryKey: programmeKey(scope, surface) }),
        cache.invalidateQueries({ queryKey: ['event', scope.eventId] }),
        cache.invalidateQueries({ queryKey: ['event-programme', scope.eventId] }),
        cache.invalidateQueries({ queryKey: ['member', scope.accountId, 'event-submission'] })])
    },
    onError: async error => {
      if (error instanceof StructuredApiError && error.status === 409) {
        await Promise.all([cache.invalidateQueries({ queryKey: programmeKey(scope, surface) }),
        cache.invalidateQueries({ queryKey: ['event', scope.eventId] }),
        cache.invalidateQueries({ queryKey: ['event-programme', scope.eventId] }),
        cache.invalidateQueries({ queryKey: ['member', scope.accountId, 'event-submission'] })])
      }
    },
  })
}

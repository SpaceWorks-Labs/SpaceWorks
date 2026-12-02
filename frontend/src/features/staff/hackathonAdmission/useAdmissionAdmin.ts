import { sessionScope } from '../eventProgramme/sessionScope'
import { useRef } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { staffRequest } from '../../../lib/api'
import { CommandSession } from '../../events/hackathonAdmission/transport'
import type { Config } from './types'

/** Admission commands; the application list itself is `useApplicationQueue` (applicationQueues.ts). */
export function useAdmissionAdmin(eventId: number) {
  const base = '/api/v1/admin/events/' + eventId
  const key = ['staff-event-admission', eventId, ...sessionScope()] as const
  const client = useQueryClient(), commands = useRef(new CommandSession())
  const action = useMutation({ mutationFn: ({ suffix, body, method = 'POST' }: {
    suffix: string; body: Record<string, unknown>; method?: 'POST' | 'PATCH'
  }) => commands.current.send<Record<string, unknown>>(base + suffix, method, body, true),
    onSuccess: () => client.invalidateQueries({ queryKey: key }) })
  return { action, base, key }
}
export function useHackathonConfig(eventId: number, enabled = true) {
  return useQuery({ queryKey: ['staff-event-admission', eventId, ...sessionScope(), 'config'],
    enabled, queryFn: () => staffRequest<Config>('/admin/events/' + eventId + '/hackathon/'), staleTime: 0, gcTime: 0, retry: false })
}

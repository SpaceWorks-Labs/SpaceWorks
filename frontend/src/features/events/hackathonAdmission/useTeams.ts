import { sessionScope } from '../../staff/eventProgramme/sessionScope'
import { useRef } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CommandSession, readMember } from './transport'
import type { Page, ProgrammeContext, Team } from './types'

export function useTeams(context: ProgrammeContext, accountId: number) {
  const client = useQueryClient(), commands = useRef(new CommandSession())
  const base = context.routes.member_base
  const key = ['event-teams', accountId, context.makerspace.id, context.event.id, ...sessionScope()] as const
  const teams = useQuery({ queryKey: [...key, 'mine'], queryFn: () => readMember<Page<Team>>(base + '/teams/'),
    staleTime: 0, gcTime: 0, retry: false, enabled: context.eligibility.eligible })
  const action = useMutation({ mutationFn: ({ suffix, body, method = 'POST' }: {
    suffix: string; body: Record<string, unknown>; method?: 'POST' | 'PATCH'
  }) => commands.current.send<Record<string, unknown>>(base + suffix, method, body),
    onSuccess: async (answer, { method }) => {
      // The next save sends the version this one made, also when the reload fails (screens-04-r3 F2).
      if (method === 'PATCH') client.setQueryData<Page<Team>>([...key, 'mine'], old => old && { ...old,
        results: old.results.map(team => team.id === answer.id ? { ...team, ...answer } : team) })
      await Promise.all([client.invalidateQueries({ queryKey: key }),
      client.invalidateQueries({ queryKey: ["team-comments"] }),
      client.invalidateQueries({ queryKey: ["event-admission", accountId] }),
      client.invalidateQueries({ queryKey: ["team-finder", accountId] }),
      client.invalidateQueries({ queryKey: ["member", accountId, "event-submission"] }),
      client.invalidateQueries({ queryKey: ["programme-sharing", "member", accountId] })]) } })
  return { key, teams, action }
}

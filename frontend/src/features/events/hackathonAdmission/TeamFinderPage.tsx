import { QueryErrors } from "../../../components/ui/QueryErrors";
import { ph, plural, t } from "@lingui/core/macro";
import { sessionScope } from '../../staff/eventProgramme/sessionScope'
import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ListLayout } from '../../../components/layouts'
import { Card, ErrorText } from '../../../components/ui'
import { ChangedElsewhereNote } from '../../../components/ui/ChangedElsewhereNote'
import { LiveStatus } from '../../../components/ui/LiveStatus'
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
import { memberRequest } from '../../../lib/api'
import { AdmissionArtwork } from './AdmissionArtwork'
import { CommandSession } from './transport'
import type { FinderCard, Page, ProgrammeContext } from './types'
import { isRetryable } from "../../../lib/api/errors";
import { useServerDraft } from "../../../lib/useServerDraft";

type FinderProfile = { id: number | null; version: number; opted_in: boolean; intro: string; skills: string[] }
export function TeamFinderPage({ context, accountId }: { context: ProgrammeContext; accountId: number }) {
  const [page, setPage] = useState(1), [skills, setSkills] = useState('')
  const commands = useRef(new CommandSession()), client = useQueryClient()
  const base = context.routes.member_base, key = ['team-finder', accountId, context.makerspace.id, context.event.id, ...sessionScope()] as const
  const [requested, setRequested] = useState<readonly number[]>([])
  const filter = useDebouncedValue(skills.trim(), 300);
  const cards = useQuery({ queryKey: [...key, page, filter], queryFn: () => memberRequest<Page<FinderCard>>(
    base.slice('/api/v1'.length) + '/team-finder/?page=' + page + '&skills=' + encodeURIComponent(filter)),
    enabled: context.programme.finder_enabled && skills.trim() === filter, staleTime: 0, gcTime: 0, retry: false })
  const own = useQuery({ queryKey: [...key, 'me'], queryFn: () => memberRequest<FinderProfile>(base.slice('/api/v1'.length) + '/team-finder/me/'),
    enabled: context.programme.finder_enabled, staleTime: 0, gcTime: 0, retry: false })
  // The form starts from the saved card, or "Show my finder card" would publish an empty one over it.
  const { value: intro, set: setIntro, saved: savedIntro, changedElsewhere: introChanged } = useServerDraft(own.data?.intro ?? '')
  const { value: profileSkills, set: setProfileSkills, saved: savedSkills, changedElsewhere: skillsChanged } = useServerDraft((own.data?.skills ?? []).join(', '))
  const action = useMutation({ mutationFn: ({ suffix, body, method = 'POST' }: { suffix: string; body: Record<string, unknown>; method?: 'POST' | 'PATCH' }) =>
    commands.current.send<Record<string, unknown>>(base + suffix, method, body), onSuccess: (answer, { method }) => {
      if (method === 'PATCH') client.setQueryData<FinderProfile>([...key, 'me'], old => old && { ...old, ...answer })
      return client.invalidateQueries({ queryKey: key })
    } })
  return <><QueryErrors queries={[own]} />{<ListLayout header={{ title: t`Find your next teammate` }} state={cards.isLoading ? { status: 'loading' }
    : cards.error ? { status: 'error', error: cards.error.message, onRetry: isRetryable(cards.error) ? () => { void cards.refetch() } : undefined } : { status: 'ready' }}
    empty={{ message: t`No teams or participants match these skills.` }}
    pagination={{ page, pageSize: 24, count: cards.data?.count ?? 0, onChange: setPage, query: cards }}
    body={{ kind: 'rows', rows: <>
      {action.error ? <ErrorText message={action.error.message} /> : null}
      {!context.programme.finder_enabled ? <p className="text-sm text-muted">{t`Team finder is not enabled for this event.`}</p> : <>
        <label className="grid gap-1 text-sm text-ink">{t`Filter skills (separate with commas)`}<input className="desk-input" maxLength={800} value={skills} onChange={e => { setSkills(e.target.value); setPage(1) }} /></label>
        <Card><form className="grid gap-3" onSubmit={event => { event.preventDefault(); action.mutate({ suffix: '/team-finder/me/', method: 'PATCH',
          body: { expected_version: own.data?.version ?? 0, opted_in: true, intro,
            skills: profileSkills.split(',').map(v => v.trim()).filter(Boolean) } }, { onSuccess: () => { savedIntro(intro); savedSkills(profileSkills) } }) }}>
          <h2 className="title-section">{t`Looking for a team?`}</h2>
          <label className="grid gap-1 text-sm text-ink">{t`Your public introduction`}<textarea className="desk-input" maxLength={500} value={intro} onChange={e => setIntro(e.target.value)} /></label>
          <label className="grid gap-1 text-sm text-ink">{t`Your chosen skills`}<input className="desk-input" maxLength={800} value={profileSkills} onChange={e => setProfileSkills(e.target.value)} /></label>
          <p className="text-sm text-muted">{t`Share chosen skills and a short introduction. Only a currently public member profile can be linked.`}</p>
          <ChangedElsewhereNote show={(introChanged || skillsChanged) && !action.isPending} />
          <div className="flex flex-wrap gap-2"><button className="desk-button-primary" type="submit" disabled={action.isPending || own.isPending || Boolean(own.error)}>{t`Show my finder card`}</button>
            {own.data?.opted_in ? <button className="desk-button" type="button" disabled={action.isPending} onClick={() => action.mutate({ suffix: '/team-finder/me/', method: 'PATCH',
              body: { expected_version: own.data!.version, opted_in: false } })}>{t`Hide my card now`}</button> : null}</div>
        </form></Card>
        {!cards.data?.results.length ? <><AdmissionArtwork kind="teams" /><p className="text-sm text-muted">{t`No matching finder cards yet.`}</p></> : null}
        {cards.data?.results.map(card => <Card key={card.kind + card.id}>
          <div className="grid gap-2"><h2 className="title-section">{card.name || card.profile?.display_name || t`Participant seeking a team`}</h2>
            <p className="whitespace-pre-wrap break-words text-sm text-ink">{card.intro}</p>
            <p className="text-sm text-muted">{card.skills.join(' · ')}{card.slots !== undefined ? ' · ' + plural(ph({ slots: card.slots }), { one: '# open place', other: '# open places' }) : ''}</p>
            {card.profile?.url ? <a className="min-h-11 py-3 text-sm text-brand-ink underline" href={card.profile.url}>{t`Public profile`}</a> : null}
            {card.kind === 'team' && requested.includes(card.id) ? <LiveStatus className="text-sm font-semibold text-ink">{t`Requested. The team leader decides.`}</LiveStatus>
              : card.kind === 'team' ? <button className="desk-button justify-self-start" type="button" disabled={action.isPending || card.slots === 0}
              onClick={() => action.mutate({ suffix: '/teams/' + card.id + '/join-request/', body: { expected_version: card.version } }, { onSuccess: () => setRequested(ids => [...ids, card.id]) })}>{t`Request to join`}</button> : null}
          </div></Card>)}
      </>}
    </> }} />}</>
}

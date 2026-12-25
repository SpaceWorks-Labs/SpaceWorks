import { ph, t } from "@lingui/core/macro";
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { memberRequest } from '../../../lib/api'
import { ErrorBlock, Field } from '../../../components/ui'
import type { Aggregate, EventScope, RoleApplication } from '../../events/contributions/types'
import { MentorDeskPage } from '../mentorDesk/MentorDeskPage'
import { MentorAssignmentsPanel } from '../mentorDesk/MentorAssignmentsPanel'
import { LiveStatus } from '../../../components/ui/LiveStatus'
import { MentorRoundSetup, roundStateLabel, type RoundConfig } from '../mentorDesk/MentorRoundSetup'
import { MentorRoundsPanel } from '../mentorDesk/MentorRoundsPanel'
import { MentorSettingsPanel, HelpCategoryEditor } from '../mentorDesk/MentorSettingsPanel'
import { MentorConflictForm } from '../mentorDesk/MentorConflictForm'
import { MentorAttentionPanel } from '../mentorDesk/MentorAttentionPanel'
import { MentorAlertRooms } from '../mentorDesk/MentorAlertRooms'
import { TeamImportPanel } from '../mentorDesk/TeamImportPanel'
import { useWholeList } from '../mentorDesk/useWholeList'
import { VolunteerManager } from '../mentorDesk/VolunteerManager'
import { ContributorSetupPanel } from '../mentorDesk/ContributorSetupPanel'
import { RoleLifecycleActions } from '../mentorDesk/RoleLifecycleActions'
import { renderContributorBuilder, RoundAnswerFields } from './ProgrammeDraftForm'
import { sessionScope } from './sessionScope'
import { useProgrammeQuery, type Readiness } from './api'

type HelpType = Aggregate & { key: string; label: string; skill_tags: string[]; priority: number; open_limit: number;
  claim_minutes: number; expiry_minutes: number; organizer_contact_action: string }
export function MentorWorkspace({ scope, manager, roundsEnabled, ownAssignmentId }: {
  scope: EventScope; manager: boolean; roundsEnabled: boolean; ownAssignmentId?: number
}) {
  const [mentorId, setMentorId] = useState(ownAssignmentId ?? 0), [roundId, setRoundId] = useState(0), [created, setCreated] = useState('')
  // Each picker holds its whole list, so a team, mentor or round past the first page can still be chosen.
  const roles = useWholeList<RoleApplication & { member_name?: string }>(scope, '/roles/', manager, { filters: { role: 'mentor', state: 'approved' } })
  const rounds = useWholeList<RoundConfig>(scope, '/mentor-rounds/', roundsEnabled, { live: true })
  const categories = useWholeList<HelpType>(scope, '/help-types/', manager)
  const allTeams = useWholeList<Aggregate & { name: string }>(scope, '/teams/', manager)
  const memberCategories = useQuery({ queryKey: ['member', scope.accountId, 'help-topics', scope.eventId, ...sessionScope()], enabled: !manager, gcTime: 0, retry: false,
    queryFn: () => memberRequest<{ results: { key: string; label: string }[] }>(`/member/makerspaces/${scope.makerspaceId}/events/${scope.eventId}/help-topics/`) })
  const round = rounds.data?.find(row => row.id === roundId)
  const readiness = useProgrammeQuery<Readiness>(scope.eventId, 'readiness')
  const teams = (allTeams.data ?? []).map(row => ({ id: row.id, label: row.name }))
  const mentors = (roles.data ?? []).filter(row => row.role === 'mentor' && row.state === 'approved').map(row => ({ id: row.id, label: row.member_name || t`Mentor ${ph({ id: row.id })}` }))
  const failed = [roles, rounds, categories, allTeams, memberCategories, ...(manager ? [readiness] : [])].filter(query => query.error)
  return <div className="grid gap-5">
    <ErrorBlock error={failed[0]?.error} onRetry={() => failed.forEach(query => void query.refetch())} />
    <MentorDeskPage scope={scope} categories={categories.data ?? memberCategories.data?.results ?? []}
      rounds={roundsEnabled ? <div className="grid gap-5">
        <Field label={t`Mentor check-in round`}><select className="desk-input" value={roundId} onChange={event => { setRoundId(Number(event.target.value)); setCreated('') }}>
          <option value={0}>{manager ? t`New round` : t`Choose a round`}</option>{rounds.data?.map(row => <option value={row.id} key={row.id}>{t`${ph({ roundName: row.label })} (${ph({ state: roundStateLabel(row.state) })})`}</option>)}</select></Field>
        {created ? <LiveStatus className="text-sm text-success-ink">{t`${ph({ roundName: created })} is saved as a draft. Open it when mentors should start visiting.`}</LiveStatus> : null}
        {manager && (round || !roundId) ? <MentorRoundSetup key={`setup-${roundId}`} scope={scope} initial={round} categories={categories.data} renderFormBuilder={renderContributorBuilder}
          onCreated={made => { setRoundId(made.id); setCreated(made.label) }} /> : null}
        {roundId ? <MentorRoundsPanel key={`visits-${roundId}`} scope={scope} roundId={roundId} sessionId={JSON.stringify(sessionScope())}
          renderForm={props => <RoundAnswerFields {...props} />} /> : null}
      </div> : undefined}
      assignmentTools={manager && readiness.data ? <MentorAssignmentsPanel scope={scope} eventVersion={readiness.data.version} teams={teams} mentors={mentors} completionReady /> : undefined}
      contributorTools={manager ? <VolunteerManager scope={scope} setupTools={<ContributorSetupPanel scope={scope} renderFormBuilder={renderContributorBuilder} />}
        renderRoleTools={row => <RoleLifecycleActions scope={scope} row={row} />} /> : undefined}
      settingsTools={<div className="grid gap-5">{manager ? <Field label={t`Mentor profile to configure`}><select className="desk-input" value={mentorId} onChange={event => setMentorId(Number(event.target.value))}>
        <option value={0}>{t`Choose a mentor`}</option>{mentors.map(row => <option key={row.id} value={row.id}>{row.label}</option>)}</select></Field> : null}
        {mentorId ? <><MentorSettingsPanel key={mentorId} scope={scope} assignmentId={mentorId} /><MentorConflictForm key={`conflict-${mentorId}`} scope={scope} assignmentId={mentorId} /></> : null}
        {manager ? <MentorAlertRooms scope={scope} /> : null}
        {manager ? <><HelpCategoryEditor scope={scope} />{categories.data?.map(row => <HelpCategoryEditor key={row.id} scope={scope} initial={row} />)}</> : null}
      </div>}
      attentionTools={roundsEnabled ? <MentorAttentionPanel scope={scope} /> : undefined}
      importTools={manager ? <TeamImportPanel scope={scope} /> : undefined} />
  </div>
}

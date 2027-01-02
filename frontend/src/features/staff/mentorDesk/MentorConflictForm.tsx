import { t } from "@lingui/core/macro";
import { useState } from 'react'
import { ActionControl, Card, Field } from '../../../components/ui'
import type { EventScope } from '../../events/contributions/types'
import { errorText, useProgrammeCommand } from '../../events/contributions/api'
import type { PickerOption } from '../AsyncSearchPicker'
import { TeamPicker } from '../eventPickers'
import { teamTitle } from './mentorNames'
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedDraft } from "../../../lib/unsavedWork";

export function MentorConflictForm({ scope, assignmentId, initial }: { scope: EventScope; assignmentId: number; initial?: { team_id: number; team_name?: string; kind: string; version: number; reason: string } }) {
  const command = useProgrammeCommand(scope, 'admin')
  const [team, setTeam] = useState<PickerOption | null>(initial ? { id: initial.team_id, label: teamTitle(initial) } : null)
  const [reason, setReason] = useState(initial?.reason ?? '')
  const [active, setActive] = useState(true)
  const [touched, setTouched] = useState(false)
  useUnsavedDraft(touched, [team?.id, reason, active])
  return <Card><h2 className="title-section">{t`Declare a team conflict`}</h2><form className="mt-4 grid gap-4" onSubmit={event => {
    event.preventDefault(); command.mutate({ path: '/mentor-conflicts/', version: initial?.version ?? 0,
      fields: { mentor_assignment_id: assignmentId, team_id: team?.id, kind: initial?.kind ?? 'declared', active, reason } }, { onSuccess: () => setTouched(false) })
  }}>
    <TeamPicker eventId={scope.eventId} label={t`Conflicting team`} value={team} onChange={next => { setTouched(true); setTeam(next) }} />
    <Field label={t`Private conflict reason`}><textarea className="desk-input" maxLength={2000} required value={reason} onChange={event => { setTouched(true); setReason(event.target.value) }} /></Field>
    {initial ? <Field label={t`Conflict state`}><select className="desk-input min-h-11" value={String(active)} onChange={event => { setTouched(true); setActive(event.target.value === 'true') }}><option value="true">{t`Active conflict`}</option><option value="false">{t`End declared conflict`}</option></select></Field> : null}
    {command.error ? <p role="alert" className="text-danger">{errorText(command.error)}</p> : null}
    {command.isSuccess ? <LiveStatus>{t`Conflict declaration saved.`}</LiveStatus> : null}
    <ActionControl primary submit action={{ label: t`Save conflict declaration`, pending: command.isPending, disabled: !team, disabledReason: team ? undefined : t`Choose a team first.` }} />
  </form></Card>
}

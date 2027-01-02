import { formatEventDateTime } from "../../events/formatEventDateTime";
import { ph, t } from "@lingui/core/macro";
import { useContext, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ListLayout } from '../../../components/layouts'
import { ActionControl, Card, Field, SegmentedControl, StatusPill } from '../../../components/ui'
import type { AdminSignup, EventScope, RoleApplication, Shift } from '../../events/contributions/types'
import { EventTimeZone } from '../../events/EventTimeInput'
import { errorText, useProgrammeCommand, useProgrammeDetail, useProgrammeList } from '../../events/contributions/api'
import { contributionRoleLabel, contributionStateLabel, shiftActionLabel, shiftAttendanceLabel } from '../../events/contributions/labels'
import { LogoLoader } from '../../../components/LogoLoader'
import { isRetryable } from "../../../lib/api/errors";
import { ROLE_QUEUES, isRoleQueue, roleQueueCount, roleQueueEmpty, roleQueueLabel, type RoleQueue } from './roleQueues'
import { useUnsavedWork } from "../../../lib/unsavedWork";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, shownBoxText } from "../../../lib/typedNumber";

/** Staff role rows carry the contributor's name (staff list only). */
type StaffRole = RoleApplication & { member_id?: number; member_name?: string }

interface AdminShift extends Shift { signups: AdminSignup[] }

function ShiftSignups({ scope, shiftId }: { scope: EventScope; shiftId: number }) {
  const query = useProgrammeDetail<AdminShift>(scope, 'admin', `/shifts/${shiftId}/`)
  const command = useProgrammeCommand(scope, 'admin')
  return <section className="mt-4 grid gap-3" aria-label={t`Shift signups`}>
    {query.isPending ? <LogoLoader label={t`Loading signups…`} size={48} className="min-h-16 py-3" /> : null}
    {query.error || command.error ? <p role="alert" className="text-danger">{errorText(query.error ?? command.error)}</p> : null}
    {query.data?.signups.map(row => <SignupCard key={row.id} row={row} command={command} />)}
  </section>
}

/** One person's shift. The corrected minutes and the reason belong to this person only. */
function SignupCard({ row, command }: { row: AdminSignup; command: ReturnType<typeof useProgrammeCommand> }) {
  const [minutes, setMinutes] = useState('')
  const [reason, setReason] = useState('')
  const corrected = parseIntegerDraft(minutes, 0, 1440)
  useUnsavedWork(Boolean(minutes || reason))
  return <Card><div className="flex flex-wrap items-center justify-between gap-3"><div>
      <h3 className="title-section">{row.member_name ? t`${ph({ memberName: row.member_name })} · Application ${ph({ assignmentId: row.assignment_id })}` : t`Member ${ph({ memberId: row.member_id })} · Application ${ph({ assignmentId: row.assignment_id })}`}</h3>
      <p className="text-sm text-muted">{row.attendance ? shiftAttendanceLabel(row.attendance) : contributionStateLabel(row.state)}{row.verified_minutes !== null ? t` · ${ph({ verifiedMinutes: row.verified_minutes })} verified minutes` : ''}</p></div>
      <div className="flex flex-wrap gap-2">{row.allowed_actions.map(action => <ActionControl key={action} action={{ label: shiftActionLabel(action), pending: command.isPending,
        disabled: action === 'adjust-hours' && (!reason.trim() || corrected.value === null),
        disabledReason: action === 'adjust-hours' && (!reason.trim() || corrected.value === null) ? t`Enter corrected minutes and a reason.` : undefined,
        confirm: action === 'no-show' ? { title: t`Record a no-show?`, message: t`This person is marked as not having attended this shift and no hours are counted. It cannot be undone here.` } : undefined,
        onClick: () => command.mutate({ path: `/shift-signups/${row.id}/${action}/`, version: row.version,
          fields: action === 'adjust-hours' ? { minutes: corrected.value, reason } : {} },
          { onSuccess: () => { if (action === 'adjust-hours') { setMinutes(''); setReason('') } } }) }} />)}</div></div>
    {row.allowed_actions.includes('adjust-hours') ? <div className="mt-3 grid gap-3">
      <Field error={minutes && corrected.error || undefined} label={t`Corrected minutes`} hint={t`For an already verified shift. Another organizer must verify your own hours.`}><input className="desk-input" type="number" min={0} max={1440} value={shownBoxText(minutes)} onChange={event => setMinutes(boxText(event.target))} /></Field>
      <Field label={t`Correction reason`}><textarea className="desk-input" maxLength={2000} value={reason} onChange={event => setReason(event.target.value)} /></Field>
    </div> : null}</Card>
}

export function VolunteerManager({ scope, setupTools, renderRoleTools }: {
  scope: EventScope; setupTools?: ReactNode; renderRoleTools?: (row: RoleApplication) => ReactNode
}) {
  const timeZone = useContext(EventTimeZone)
  const [tab, setTab] = useState('roles')
  const [page, setPage] = useState(1)
  const [selectedShift, setSelectedShift] = useState<number | null>(null)
  // Role applications by queue (`?roleQueue=`): To approve first, then approved, closed and all.
  const [params, setParams] = useSearchParams()
  const queue: RoleQueue = isRoleQueue(params.get('roleQueue')) ? params.get('roleQueue') as RoleQueue : 'to_approve'
  const changeQueue = (next: string) => { setPage(1); setParams(previous => { const values = new URLSearchParams(previous); values.set('roleQueue', next); return values }) }
  const roles = useProgrammeList<StaffRole>(scope, 'admin', '/roles/', page, false, tab === 'roles', { state: ROLE_QUEUES.find(row => row.key === queue)!.states.join(',') })
  const counts = roles.data?.state_counts
  const shifts = useProgrammeList<Shift>(scope, 'admin', '/shifts/', page, false, tab === 'shifts')
  const command = useProgrammeCommand(scope, 'admin')
  const query = tab === 'roles' ? roles : shifts
  return <ListLayout header={{ title: t`Event contributors`, subtitle: t`Approve applications, manage shifts, and verify completed work.` }}
    tabs={[{ key: 'roles', label: t`Applications and roles` }, { key: 'shifts', label: t`Shifts and hours` }, ...(setupTools ? [{ key: 'setup', label: t`Setup` }] : [])]} activeTab={tab}
    onTabChange={key => { setTab(key); setPage(1); setSelectedShift(null) }}
    state={tab === 'setup' ? { status: 'ready' } : query.isPending ? { status: 'loading' } : query.isError ? { status: 'error', error: errorText(query.error), onRetry: isRetryable(query.error) ? () => { void query.refetch() } : undefined } : { status: 'ready' }}
    isEmpty={tab === 'shifts' && !query.data?.results.length} empty={{ message: t`No shifts yet. Add shifts to a volunteer posting in Setup.` }}
    pagination={{ page, pageSize: 24, count: query.data?.count ?? 0, onChange: setPage, query }}
    body={{ kind: 'rows', rows: <>{command.error ? <p role="alert" className="text-danger">{errorText(command.error)}</p> : null}
      {tab === 'roles' ? <SegmentedControl label={t`Application queue`} value={queue} onChange={changeQueue}
        options={ROLE_QUEUES.map(row => { const count = roleQueueCount(counts, row.key); return { value: row.key, label: count === undefined ? roleQueueLabel(row.key) : t`${ph({ roleQueueLabel: roleQueueLabel(row.key) })} (${count})` }; })} /> : null}
      {tab === 'roles' && roles.data && !roles.data.results.length ? <p className="text-sm text-muted">{roleQueueEmpty(queue)}</p> : null}
      {tab === 'setup' ? setupTools : tab === 'roles' ? roles.data?.results.map(row => <Card key={row.id}><div className="flex flex-wrap items-center justify-between gap-3">
        <div><h2 className="title-section">{row.member_name ? t`${ph({ memberName: row.member_name })} · ${ph({ contributionRoleLabel: contributionRoleLabel(row.role) })}` : t`Application ${ph({ id: row.id })} · ${ph({ contributionRoleLabel: contributionRoleLabel(row.role) })}`}</h2><StatusPill label={contributionStateLabel(row.state)} tone="neutral" /></div>
        <div className="flex gap-2">{['applied', 'proposed'].includes(row.state) ? <ActionControl action={{ label: t`Approve`, pending: command.isPending,
          onClick: () => command.mutate({ path: `/roles/${row.id}/approve/`, version: row.version }) }} /> : null}
          {['approved', 'applied', 'proposed'].includes(row.state) ? <ActionControl action={{ label: t`Revoke role`, pending: command.isPending,
            confirm: { title: t`Revoke this role?`, message: t`Its role and future shift permissions will end. Contribution history stays on record.` },
            onClick: () => command.mutate({ path: `/roles/${row.id}/revoke/`, version: row.version }) }} /> : null}</div>
      </div>{renderRoleTools?.(row)}</Card>) : shifts.data?.results.map(row => <Card key={row.id}><div className="flex flex-wrap items-center justify-between gap-3"><div>
        <h2 className="title-section">{row.task}</h2><p className="text-sm text-muted">{formatEventDateTime(row.starts_at, timeZone)} · {row.kind === 'office_hours' ? t`Office hours` : t`Volunteer shift`}</p>
        {row.available !== null ? <StatusPill label={row.available === 0 ? t`Full · ${ph({ capacity: row.capacity })} places` : t`${ph({ taken: row.capacity - row.available })} of ${ph({ capacity: row.capacity })} places taken`} tone={row.available === 0 ? 'success' : 'neutral'} /> : null}</div>
        <ActionControl action={{ label: t`View signups and hours`, onClick: () => setSelectedShift(selectedShift === row.id ? null : row.id) }} /></div>
        {selectedShift === row.id ? <ShiftSignups scope={scope} shiftId={row.id} /> : null}</Card>)}
    </> }} />
}

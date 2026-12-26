import { ph, t } from "@lingui/core/macro";
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { eventOptions } from '../eventTicketingApi'
import { ActionControl, ErrorBlock, Field } from '../../../components/ui'
import type { EventScope, RoleApplication } from '../../events/contributions/types'
import { errorText, useProgrammeCommand } from '../../events/contributions/api'
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedForm, useUnsavedWork } from '../../../lib/unsavedWork'
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, shownBoxText } from "../../../lib/typedNumber";

/** G mounts after registering the C2 completion contracts. */
export function RoleLifecycleActions({ scope, row }: { scope: EventScope; row: RoleApplication & { imported_inert?: boolean } }) {
  const command = useProgrammeCommand(scope, 'admin')
  const [reason, setReason] = useState('')
  const [reference, setReference] = useState('')
  const [kind, setKind] = useState('training')
  const [ticket, setTicket] = useState('')
  const [admitting, setAdmitting] = useState(false)
  const tickets = useQuery({ queryKey: ['event', scope.eventId, 'ticket-types', 'contributor'], enabled: admitting, retry: false,
    queryFn: async () => (await eventOptions<{ id: number; name: string; purpose?: string }>(`/admin/events/${scope.eventId}/ticket-types/`)).filter(row => row.purpose === 'contributor') })
  const [capacityPolicy, setCapacityPolicy] = useState('event_capacity')
  const [doneKind, setDoneKind] = useState('training')
  const [doneReference, setDoneReference] = useState('')
  const requirement = parseIntegerDraft(reference, 1), doneRequirement = parseIntegerDraft(doneReference, 1)
  useUnsavedWork(doneReference !== '')
  const reasonSent = useUnsavedForm(reason), referenceSent = useUnsavedForm(reference)
  const [verified, setVerified] = useState('')
  const actions = row.imported_inert ? ['reconfirm'] : row.state === 'approved' ? ['complete', 'reopen-answers'] : ['proposed', 'applied'].includes(row.state) ? ['reject', 'reopen-answers'] : []
  const labels: Record<string, string> = {
    complete: t`Complete role`,
    'reopen-answers': t`Reopen answers as a new revision`,
    reconfirm: t`Request imported role reconfirmation`,
    reject: t`Decline application`,
  }
  return <div className="mt-4 grid gap-3">
    <Field label={t`Reason for application ${ph({ id: row.id })}`}><textarea className="desk-input" maxLength={2000} value={reason} onChange={event => setReason(event.target.value)} /></Field>
    <div className="flex flex-wrap gap-2">{actions.map(action => <ActionControl key={action} action={{ label: labels[action] ?? t`Role action`,
      pending: command.isPending, disabled: !reason.trim(), disabledReason: !reason.trim() ? t`Add a reason first.` : undefined,
      onClick: () => command.mutate({ path: `/roles/${row.id}/${action}/`, version: row.version, fields: { reason } }, { onSuccess: reasonSent }) }} />)}</div>
    <details><summary className="min-h-11 cursor-pointer py-3 font-semibold">{t`Training or briefing exception`}</summary>
      <p className="mb-3 text-sm text-muted">{t`Waiver and code-of-conduct evidence remain required.`}</p>
      <Field label={t`Exception kind for application ${ph({ id: row.id })}`}><select className="desk-input min-h-11" value={kind} onChange={event => setKind(event.target.value)}><option value="training">{t`Training`}</option><option value="briefing">{t`Briefing`}</option></select></Field>
      <Field error={reference && requirement.error || undefined} label={t`Requirement ID for application ${ph({ id: row.id })}`}><input className="desk-input" type="number" min={1} value={shownBoxText(reference)} onChange={event => setReference(boxText(event.target))} /></Field>
      <ActionControl action={{ label: t`Record requirement exception`, pending: command.isPending, disabled: !reason.trim() || requirement.value === null,
        onClick: () => command.mutate({ path: `/roles/${row.id}/requirement-overrides/`, version: row.version, fields: { reason, kind, reference_id: requirement.value } },
          { onSuccess: () => { reasonSent(); referenceSent() } }) }} />
    </details>
    {row.state === 'approved' && !row.imported_inert ? <details><summary className="min-h-11 cursor-pointer py-3 font-semibold">{t`Verify a completed training or briefing`}</summary>
      <p className="mb-3 text-sm text-muted">{t`A second organizer confirms the contributor finished it. You cannot verify your own role.`}</p>
      <Field label={t`Completed kind for application ${ph({ id: row.id })}`}><select className="desk-input min-h-11" value={doneKind} onChange={event => setDoneKind(event.target.value)}><option value="training">{t`Training`}</option><option value="briefing">{t`Briefing`}</option></select></Field>
      <Field error={doneReference && doneRequirement.error || undefined} label={t`Completed requirement ID for application ${ph({ id: row.id })}`}><input className="desk-input" type="number" min={1} value={shownBoxText(doneReference)} onChange={event => setDoneReference(boxText(event.target))} /></Field>
      <ActionControl action={{ label: t`Record completion`, pending: command.isPending, disabled: doneRequirement.value === null,
        onClick: () => command.mutate({ path: `/roles/${row.id}/requirement-completions/`, version: row.version, fields: { kind: doneKind, reference_id: doneRequirement.value } },
          { onSuccess: () => { setVerified(doneReference); setDoneReference('') } }) }} />
      {verified ? <LiveStatus className="text-sm text-muted">{t`Completion of requirement ${verified} recorded.`}</LiveStatus> : null}
    </details> : null}
    {row.state === 'approved' && !row.imported_inert ? <details onToggle={event => { if (event.currentTarget.open) setAdmitting(true) }}><summary className="min-h-11 cursor-pointer py-3 font-semibold">{t`Admit with a contributor ticket`}</summary>
      <ErrorBlock error={tickets.error} onRetry={() => void tickets.refetch()} />
      {tickets.data?.length === 0 ? <p className="text-sm text-muted">{t`This event has no contributor ticket yet. Add one under Tickets first.`}</p> : null}
      <Field label={t`Contributor ticket for application ${ph({ id: row.id })}`}><select className="desk-input min-h-11" value={ticket} onChange={event => setTicket(event.target.value)}>
        <option value="">{tickets.isLoading ? t`Loading tickets…` : t`Choose a ticket`}</option>{tickets.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></Field>
      <Field label={t`Capacity policy for application ${ph({ id: row.id })}`}><select className="desk-input min-h-11" value={capacityPolicy} onChange={event => setCapacityPolicy(event.target.value)}><option value="event_capacity">{t`Count against event capacity`}</option><option value="reserved_contributor_capacity">{t`Use configured contributor capacity`}</option></select></Field>
      <ActionControl action={{ label: t`Admit contributor`, pending: command.isPending, disabled: !ticket,
        onClick: () => command.mutate({ path: `/roles/${row.id}/admit/`, version: row.version, fields: { ticket_type_id: Number(ticket), capacity_policy: capacityPolicy } }) }} />
    </details> : null}
    {command.error ? <p role="alert" className="text-danger">{errorText(command.error)}</p> : null}
  </div>
}

import { ph, t } from "@lingui/core/macro";
import { useState } from 'react'
import { Card, ErrorBlock, Field } from '../../../components/ui'
import { errorText, useProgrammeCommand } from '../../events/contributions/api'
import type { Aggregate, EventScope, Shift } from '../../events/contributions/types'
import { SetupText, SetupTime, Toggle, ids, iso, localDate, tags, edited, useStartingRow } from './setupFields'
import { mentorTitle } from './mentorNames'
import { useWholeList } from './useWholeList'
import { BoxArt } from '../../../components/BoxSpinner'
import { useUnsavedDraft } from '../../../lib/unsavedWork';

export interface ShiftConfig extends Shift {
  signup_deadline: string; mentor_assignment_id: number | null; grace_minutes: number
  approval_required: boolean; waitlist_enabled: boolean; permission_preset: string[]
  requirements: { training_ids?: number[]; briefing_ids?: number[]; host_waiver_required?: boolean }
}
/** One required choice by name. A saved row that is no longer offered stays selected, so saving cannot change it unnoticed. */
function Choice({ label, empty, value, onChange, choices, kept }: {
  label: string; empty: string; value: string; onChange: (value: string) => void; choices: { id: number; label: string }[]; kept: string
}) {
  return <Field label={label}><select className="desk-input min-h-11" required value={value} onChange={event => onChange(event.target.value)}>
    <option value="">{empty}</option>
    {value && !choices.some(row => String(row.id) === value) ? <option value={value}>{kept}</option> : null}
    {choices.map(row => <option key={row.id} value={row.id}>{row.label}</option>)}</select></Field>
}
const newShift = { version: 0 } as ShiftConfig
export function ShiftEditor({ scope, initial: latest, onSaved }: { scope: EventScope; initial?: ShiftConfig; onSaved: () => void }) {
  const [startingRow] = useStartingRow(latest ?? newShift)
  const initial = latest ? startingRow : undefined
  const command = useProgrammeCommand(scope, 'admin')
  const [posting, setPosting] = useState(String(initial?.posting_id ?? ''))
  const [kind, setKind] = useState(initial?.kind ?? 'volunteer')
  const [mentor, setMentor] = useState(String(initial?.mentor_assignment_id ?? ''))
  const [task, setTask] = useState(initial?.task ?? '')
  const [zone, setZone] = useState(initial?.zone ?? '')
  const [start, setStart] = useState(localDate(initial?.starts_at))
  const [end, setEnd] = useState(localDate(initial?.ends_at))
  const [deadline, setDeadline] = useState(localDate(initial?.signup_deadline))
  const [capacity, setCapacity] = useState(String(initial?.capacity ?? 0))
  const [grace, setGrace] = useState(String(initial?.grace_minutes ?? 15))
  const [waitlist, setWaitlist] = useState(initial?.waitlist_enabled ?? true)
  const [approval, setApproval] = useState(initial?.approval_required ?? true)
  const [training, setTraining] = useState(initial?.requirements.training_ids?.join(', ') ?? '')
  const [briefing, setBriefing] = useState(initial?.requirements.briefing_ids?.join(', ') ?? '')
  const [waiver, setWaiver] = useState(initial?.requirements.host_waiver_required ?? false)
  const [permissions, setPermissions] = useState(initial?.permission_preset.join(', ') ?? '')
  const [state, setState] = useState<string>(initial?.state ?? 'open')
  const [cancel, setCancel] = useState(false)
  const [reason, setReason] = useState('')
  const [error, setError] = useState<unknown>(null)
  useUnsavedDraft(true, [posting, kind, mentor, task, zone, start, end, deadline, capacity, grace, waitlist, approval, training, briefing, waiver, permissions, state, cancel, reason])
  const postings = useWholeList<Aggregate & { title: string }>(scope, '/volunteer-postings/')
  const mentors = useWholeList<Aggregate & { member_name?: string }>(scope, '/roles/', kind === 'office_hours', { filters: { role: 'mentor', state: 'approved' } })
  const postingChoices = (postings.data ?? []).map(row => ({ id: row.id, label: row.title }))
  const mentorChoices = (mentors.data ?? []).map(row => ({ id: row.id, label: mentorTitle({ mentor_assignment_id: row.id, mentor_name: row.member_name }) }))
  return <Card><h2 className="title-section">{initial ? t`Edit shift or office hours` : t`Create shift or office hours`}</h2>
    <form className="mt-4 grid gap-4" onSubmit={event => {
      event.preventDefault(); setError(null)
      try {
        const postingId = ids(posting)
        if (postingId.length !== 1) throw new Error(t`Choose a posting.`)
        command.mutate({ path: initial ? `/shifts/${initial.id}/` : '/shifts/', method: initial ? 'PATCH' : 'POST', version: initial?.version ?? 0,
          fields: edited(initial, { posting_id: postingId[0], kind, mentor_assignment_id: kind === 'office_hours' ? Number(mentor) : null,
            task, zone, starts_at: iso(start), ends_at: iso(end), signup_deadline: iso(deadline), capacity: Number(capacity), grace_minutes: Number(grace),
            waitlist_enabled: waitlist, approval_required: approval, state, permission_preset: tags(permissions),
            requirements: { training_ids: ids(training), briefing_ids: ids(briefing), host_waiver_required: waiver },
            ...(initial && kind === 'office_hours' && cancel ? { cancel_bookings: true, reason } : {}) }) }, { onSuccess: onSaved })
      } catch (cause) { setError(cause) }
    }}>
      <ErrorBlock error={postings.error || mentors.error} onRetry={() => { void postings.refetch(); if (kind === 'office_hours') void mentors.refetch() }} />
      <Choice label={t`Posting`} empty={postings.isLoading ? t`Loading postings…` : t`Choose a posting`} value={posting} onChange={setPosting} choices={postingChoices}
        kept={t`Posting ${ph({ id: posting })}`} />
      <Field label={t`Shift kind`}><select className="desk-input min-h-11" value={kind} onChange={event => setKind(event.target.value as typeof kind)}><option value="volunteer">{t`Volunteer duty`}</option><option value="office_hours">{t`Office hours · one place per team`}</option></select></Field>
      {kind === 'office_hours' ? <Choice label={t`Mentor`} empty={mentors.isLoading ? t`Loading mentors…` : t`Choose a mentor`} value={mentor} onChange={setMentor}
        choices={mentorChoices} kept={t`Mentor ${ph({ mentorAssignmentId: mentor })}`} /> : null}
      <SetupText label={t`Task`} value={task} onChange={setTask} required /><SetupText label={t`Zone`} value={zone} onChange={setZone} />
      <SetupTime label={t`Shift starts`} value={start} onChange={setStart} required />
      <SetupTime label={t`Shift ends`} value={end} onChange={setEnd} required />
      <SetupTime label={t`Signup deadline`} value={deadline} onChange={setDeadline} required />
      <SetupText label={t`Capacity (0 is unlimited)`} type="number" value={capacity} onChange={setCapacity} />
      <SetupText label={t`Grace minutes (0–60)`} type="number" value={grace} onChange={setGrace} />
      <Toggle checked={waitlist} onChange={setWaitlist}>{t`Enable waitlist`}</Toggle><Toggle checked={approval} onChange={setApproval}>{t`Approve signups individually`}</Toggle>
      <Toggle checked={waiver} onChange={setWaiver}>{t`Host waiver required`}</Toggle>
      <SetupText label={t`Required training IDs`} value={training} onChange={setTraining} /><SetupText label={t`Required briefing IDs`} value={briefing} onChange={setBriefing} />
      <SetupText label={t`Duty permissions, separated by commas`} value={permissions} onChange={setPermissions} />
      <Field label={t`Shift state`}><select className="desk-input min-h-11" value={state} onChange={event => setState(event.target.value)}><option value="open">{t`Open`}</option><option value="closed">{t`Closed`}</option></select></Field>
      {initial && kind === 'office_hours' ? <><Toggle checked={cancel} onChange={setCancel}>{t`Cancel existing team bookings and notify teams before rescheduling`}</Toggle>
        {cancel ? <Field label={t`Reschedule reason`}><textarea className="desk-input" required maxLength={2000} value={reason} onChange={event => setReason(event.target.value)} /></Field> : null}</> : null}
      {error || command.error ? <p role="alert" className="text-danger">{errorText(error ?? command.error)}</p> : null}
      <button type="submit" className="desk-button-primary min-h-11" disabled={command.isPending}>{command.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save shift`}</button>
    </form></Card>
}

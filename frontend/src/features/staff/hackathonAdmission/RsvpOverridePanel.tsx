import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ActionControl, Card, ErrorText } from '../../../components/ui'
import { LiveStatus } from '../../../components/ui/LiveStatus'
import { commandErrorText } from '../../events/programmeCommandErrors'
import { CommandSession } from '../../events/hackathonAdmission/transport'
import { EventTimeInput } from '../../events/EventTimeInput'

/** One applicant's RSVP, changed by staff. Give it `key={applicationId}`: what was typed belongs to that applicant. */
export function RsvpOverridePanel({ eventId, applicationId, version, name }: { eventId: number; applicationId: number; version: number; name: string }) {
  const commands = useRef(new CommandSession()), client = useQueryClient()
  // It opens below the queue: move there, so it is seen and read out.
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { heading.current?.focus() }, [])
  const [deadline, setDeadline] = useState<string | null>(null), [reason, setReason] = useState('participant_requested')
  const [decision, setDecision] = useState('accept')
  // Each recorded override raises the application's version; the next one must be based on that, not on the row as it was opened.
  const [latest, setLatest] = useState(version)
  const [recorded, setRecorded] = useState('')
  const action = useMutation({ mutationFn: (extend: boolean) => commands.current.send<{ version?: number }>('/api/v1/admin/events/' + eventId
    + '/applications/' + applicationId + (extend ? '/extend-rsvp/' : '/rsvp-on-behalf/'), 'POST', {
      expected_version: Math.max(version, latest), reason_code: reason, ...(extend ? { rsvp_due_at: deadline } : { decision }) }, true),
    onMutate: () => setRecorded(''),
    onSuccess: (reply, extend) => {
      if (reply?.version) setLatest(reply.version)
      setRecorded(extend ? t`New deadline recorded for ${name}.` : t`Reply recorded for ${name}.`)
      return client.invalidateQueries({ queryKey: ['staff-event-admission', eventId] })
    } })
  const outcome = decision === 'accept' ? t`${name} takes the offered place. They are told that staff recorded it.` : decision === 'decline' ? t`${name} gives up the offered place. It can go to someone else. They are told that staff recorded it.`
    : t`${name} moves to the waitlist and gives up the offered place. They are told that staff recorded it.`
  return <Card><section className="grid gap-3" aria-label={t`RSVP overrides`}><h2 ref={heading} tabIndex={-1} className="title-section outline-none">{t`RSVP help for ${name}`}</h2>
    <p className="text-sm text-muted">{t`An override records your reason and notifies the participant. It cannot bypass confirmed-seat capacity.`}</p>
    <label className="grid gap-1 text-sm text-ink">{t`Reason`}<select className="desk-input" value={reason} onChange={e => setReason(e.target.value)}>
      <option value="participant_requested">{t`Participant requested assistance`}</option><option value="organizer_extension">{t`Organizer extended the deadline`}</option></select></label>
    <EventTimeInput label={t`New deadline`} value={deadline} onChange={setDeadline} />
    <button className="desk-button justify-self-start" type="button" disabled={!deadline || action.isPending} onClick={() => action.mutate(true)}>{t`Extend RSVP deadline`}</button>
    <label className="grid gap-1 text-sm text-ink">{t`Participant decision`}<select className="desk-input" value={decision} onChange={e => setDecision(e.target.value)}>
      <option value="accept">{t`Accept`}</option><option value="decline">{t`Decline`}</option><option value="waitlist">{t`Choose waitlist`}</option></select></label>
    <ActionControl className="justify-self-start" action={{ label: t`Record RSVP on behalf`, disabled: action.isPending, onClick: () => action.mutate(false),
      confirm: { title: t`Record this reply for ${name}?`, message: outcome, confirmLabel: t`Record reply` } }} />
    {recorded ? <LiveStatus className="text-sm text-success-ink">{recorded}</LiveStatus> : null}
    {action.error ? <ErrorText message={commandErrorText(action.error)} /> : null}
  </section></Card>
}

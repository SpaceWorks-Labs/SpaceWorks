import { formatEventDateTime } from "../formatEventDateTime";
import { ph, t } from "@lingui/core/macro";
import { useQuery } from '@tanstack/react-query'
import { Clock, Users } from 'lucide-react'
import { useParams } from 'react-router-dom'
import { useChargesOn } from '../../../lib/charges'
import { DetailLayout } from '../../../components/layouts'
import { ActionControl, Card, ErrorText, StatusBadge } from '../../../components/ui'
import { formatMoney } from '../../../lib/money'
import { stageReadinessErrorText } from '../programmeCommandErrors'
import { readMember } from './transport'
import { AnswerDateReview } from './AnswerDateReview'
import { HostConsentRepair } from './HostConsentRepair'
import type { Application } from './types'
import { applicationStateLabel } from './labels'

const saveStateLabel = (state: string) => {
  switch (state) {
    case 'pending': return t`Waiting to save`
    case 'applied': return t`Saved`
    case 'conflict': return t`Needs your review`
    default: return t`Not saved`
  }
}

export function ApplicationStatus({ application, leaveOnly, timeZone, pending, error, onAction, onRepair, onReapply, onDateReview }: {
  application: Application; /** The event's rules refuse this person: only decline and withdraw remain. */ leaveOnly?: boolean; /** The event's zone: the reply deadline is read on its clock. */ timeZone?: string; pending: boolean; error: Error | null
  onDateReview: (body: Record<string, unknown>) => void
  onRepair: (body: Record<string, unknown>) => void; onReapply: () => void
  onAction: (action: 'accept' | 'decline' | 'waitlist' | 'withdraw') => void
}) {
  const intent = useQuery({ queryKey: ['saved-detail-intent', application.save_intent?.operation_id],
    queryFn: () => readMember<{ state: string }>(application.save_intent!.status_url), enabled: Boolean(application.save_intent),
    refetchInterval: q => q.state.data?.state === 'pending' ? 2000 : false, staleTime: 0, gcTime: 0, retry: false })
  const offered = application.state === 'offered'
  const teamOffer = (application.cohort_size ?? 1) > 1
  const showPrice = useChargesOn('events', useParams().slug) // #184: free events show no quote
  return <DetailLayout title={t`Your application`} state={{ status: 'ready' }} status={<StatusBadge status={application.state} label={applicationStateLabel(application.state)} />}
    main={<div className="grid gap-4">
      {error ? <ErrorText message={stageReadinessErrorText(error) ?? error.message} /> : null}
      <Card><div className="flex items-start gap-3 text-ink"><Clock aria-hidden="true" className="size-5 shrink-0" /><div>
        <h2 className="title-section">{offered ? t`A place is on offer` : application.state === 'confirmed' ? t`Your place is confirmed` : t`Application progress`}</h2>
        <p className="mt-1 text-sm text-muted">{offered ? t`Reply before the deadline. Offers can exceed the number of confirmed seats; a seat is reserved when your RSVP completes.`
          : application.state === 'submitted' ? t`Your application is with the event team. A decision appears here after it is released.`
          : application.state === 'waitlisted' ? t`You are on the waitlist. We will let you know when a place can be offered.` : t`Your latest application state is shown above.`}</p>
        {application.rsvp_due_at ? <p className="mt-2 text-sm">{t`Reply by ${ph({ dateTime: formatEventDateTime(application.rsvp_due_at, timeZone) })}.`}</p> : null}
      </div></div></Card>
      {leaveOnly ? <p className="text-sm text-ink">{t`This account does not currently meet the event's admission requirements. You can still give up your entry.`}</p> : <>
        <AnswerDateReview application={application} pending={pending} onReview={onDateReview} />
        <HostConsentRepair application={application} pending={pending} onRepair={onRepair} />
      </>}
      {!leaveOnly && application.allowed_actions.includes("edit") ? <button className="desk-button" type="button" disabled={pending} onClick={onReapply}>{application.state === 'submitted' ? t`Edit application answers` : t`Start reapplication`}</button> : null}
      {application.rsvp_accepted_at && offered ? <p className="flex items-center gap-2 text-sm text-ink"><Users aria-hidden="true" className="size-5" />{t`Your reply is saved. Your whole team must accept before confirmation.`}</p> : null}
      {offered ? <div className="flex flex-wrap gap-3">
        {leaveOnly ? null : <button className="desk-button-primary" type="button" disabled={pending || Boolean(application.rsvp_accepted_at)} onClick={() => onAction('accept')}>{t`Accept offer`}</button>}
        <ActionControl action={{ label: t`Decline offer`, disabled: pending,
          confirm: { title: t`Decline your place?`, message: teamOffer
            ? t`Your whole team loses this offer. To be considered again, you would need to reapply.`
            : t`Your place goes to someone else. To be considered again, you would need to reapply.`, confirmLabel: t`Decline offer` },
          onClick: () => onAction('decline') }} />
        {leaveOnly ? null : <ActionControl action={{ label: t`Choose waitlist`, disabled: pending,
          confirm: { title: t`Give up this offer and join the waitlist?`, message: teamOffer
            ? t`Your whole team loses this offer and moves to the waitlist.`
            : t`Your place goes to the next applicant and you go back on the waitlist.`, confirmLabel: t`Join the waitlist` },
          onClick: () => onAction('waitlist') }} />}
      </div> : null}
      {application.allowed_actions.includes('withdraw') ? <span className="justify-self-start"><ActionControl action={{ label: t`Withdraw application`, tone: 'danger', disabled: pending,
        confirm: { title: t`Withdraw your application?`, message: teamOffer
          ? t`This ends the entry of your whole team, not only yours. The organisers stop reviewing it and any place offered to the team is released. This cannot be undone.`
          : t`The organisers stop reviewing it and any place offered to you is released. This cannot be undone.`, confirmLabel: t`Withdraw application` },
        onClick: () => onAction('withdraw') }} /></span> : null}
      {showPrice && application.admission.quote ? <p className="text-sm text-ink">{t`Ticket quote: ${ph({ money: formatMoney(application.admission.quote.amount, application.admission.quote.currency) })}. Charges are recorded when your place is confirmed.`}</p> : null}
      <p role="status" className={application.save_intent ? "text-sm text-muted" : "sr-only"}>{application.save_intent ? <>{t`Saved details: ${ph({ state: saveStateLabel(intent.data?.state ?? application.save_intent.state) })}.`}{['conflict', 'failed'].includes(intent.data?.state ?? '') ? <>{" "}{t`Your application succeeded. Review your Saved details to resolve the separate save.`}</> : null}</> : null}</p>
      {intent.error ? <ErrorText message={t`Your application succeeded. Saved-detail status is temporarily unavailable.`} /> : null}
    </div>} />
}

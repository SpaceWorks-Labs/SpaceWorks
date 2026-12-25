import { Trans } from "@lingui/react/macro";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ListLayout } from '../../../components/layouts'
import { Card, ErrorText, RelativeTime, StatusBadge } from '../../../components/ui'
import { AdmissionArtwork } from '../../events/hackathonAdmission/AdmissionArtwork'
import { applicationStateLabel } from '../../events/hackathonAdmission/labels'
import { ApplicationAnswers } from './ApplicationAnswers'
import { DecisionBatchPanel } from './DecisionBatchPanel'
import { OUTCOMES, outcomeLabel, type DecisionOutcome } from './decisionSummary'
import { useAdmissionAdmin } from './useAdmissionAdmin'
import { APPLICATION_QUEUES, DEFAULT_APPLICATION_QUEUE, applicationQueueCount, applicationQueueEmpty, applicationQueueLabel,
  isApplicationQueue, useApplicationQueue, type ApplicationQueue } from './applicationQueues'
import type { DecisionSelection, ReviewApplication } from './types'
import { isRetryable } from "../../../lib/api/errors";

/** States a decision batch accepts (admission_decisions.py): new, waitlisted, or a rejection being reconsidered. */
const DECIDABLE = ['submitted', 'waitlisted', 'rejected']

/**
 * The event's application queues (New, Offered, Waitlisted, Confirmed, Not selected, Declined or
 * expired, All). The queue lives in `?applicationQueue=` so a link opens the same queue; the page
 * resets when the queue changes.
 */
export function AdmissionPanel({ makerspaceId, eventId, configVersion, reviewers, onReview, onSelectApplication, canManage = false }: {
  makerspaceId: number; eventId: number; configVersion: number; /** Undefined until the whole list has arrived. */
  reviewers: Array<{ id: number; label: string }> | undefined
  onReview: (reviewId: number) => void
  onSelectApplication?: (subject: { id: number; version: number; name: string }) => void
  canManage?: boolean
}) {
  const [params, setParams] = useSearchParams()
  const queue: ApplicationQueue = isApplicationQueue(params.get('applicationQueue')) ? params.get('applicationQueue') as ApplicationQueue : DEFAULT_APPLICATION_QUEUE
  const [page, setPage] = useState(1), [selected, setSelected] = useState<Record<string, DecisionSelection & { name: string }>>({})
  const [resumeBatchId, setResumeBatchId] = useState<number | null>(null)
  const [outcome, setOutcome] = useState<DecisionOutcome>('offer')
  const [reviewerIds, setReviewerIds] = useState<number[]>([])
  const { action } = useAdmissionAdmin(eventId)
  const applications = useApplicationQueue({ makerspaceId, eventId, queue, page })
  const counts = applications.data?.state_counts
  const changeQueue = (next: string) => {
    setPage(1)
    setParams(previous => { const values = new URLSearchParams(previous); values.set('applicationQueue', next); return values })
  }
  const key = (app: ReviewApplication) => app.cohort_id ? 'cohort:' + app.cohort_id : 'application:' + app.id
  const choose = (app: ReviewApplication, checked: boolean) => {
    const next = { ...selected }
    if (checked) next[key(app)] = { ...(app.cohort_id ? { cohort_id: app.cohort_id } : { application_id: app.id }),
      expected_version: app.cohort_id ? app.cohort_version! : app.version, outcome, reason_code: 'review_complete', name: app.alias }
    else delete next[key(app)]
    setSelected(next)
  }
  // The menu decides for everybody ticked, so no earlier tick can keep a decision the screen no longer shows.
  const decideAll = (next: DecisionOutcome) => { setOutcome(next); setSelected(Object.fromEntries(Object.entries(selected).map(([id, row]) => [id, { ...row, outcome: next }]))) }
  const decideOne = (id: string, next: DecisionOutcome) => setSelected({ ...selected, [id]: { ...selected[id], outcome: next } })
  const shown = new Set((applications.data?.results ?? []).map(key))
  const elsewhere = Object.keys(selected).filter(id => !shown.has(id)).length
  const nothingYet = applicationQueueCount(counts, 'all') === 0
  return <ListLayout header={{ title: t`Applications`, subtitle: canManage ? t`Select applications, stage a private decision batch, then release it.` : t`Applications assigned to you for review.` }}
    tabs={APPLICATION_QUEUES.map(row => ({ key: row.key, label: applicationQueueLabel(row.key), count: applicationQueueCount(counts, row.key) }))}
    activeTab={queue} onTabChange={changeQueue}
    state={applications.isLoading ? { status: 'loading' } : applications.error
      ? { status: 'error', error: applications.error.message, onRetry: isRetryable(applications.error) ? () => { void applications.refetch() } : undefined } : { status: 'ready' }}
    empty={{ message: applicationQueueEmpty(queue) }} pagination={{ page, pageSize: 24, count: applications.data?.count ?? 0, onChange: setPage, query: applications }}
    body={{ kind: 'rows', rows: <>
      {action.error ? <ErrorText message={action.error.message} /> : null}
      {nothingYet ? <><AdmissionArtwork kind="applications" /><p className="text-sm text-muted">{applicationQueueEmpty('all')}</p></> : null}
      {!nothingYet && applications.data && !applications.data.results.length ? <p className="text-sm text-muted">{applicationQueueEmpty(queue)}</p> : null}
      {canManage && !nothingYet ? <Card><div className="grid gap-3"><label className="grid gap-1 text-sm text-ink">{t`Decision for everyone selected`}<select className="desk-input" value={outcome} onChange={e => decideAll(e.target.value as DecisionOutcome)}>
          {OUTCOMES.map(value => <option key={value} value={value}>{outcomeLabel(value)}</option>)}</select></label>
        {elsewhere ? <p className="text-sm text-muted">{plural(ph({ elsewhere }), { one: '# selected application is on another page or queue. It is listed below.', other: '# selected applications are on other pages or queues. They are listed below.' })}
          {' '}<button type="button" className="desk-button" onClick={() => setSelected({})}>{t`Clear selection`}</button></p> : null}
        <fieldset className="grid gap-1"><legend className="text-sm font-semibold text-ink">{t`Eligible reviewers`}</legend>
          {!reviewers ? <p className="text-sm text-muted">{t`The list of reviewers is not loaded yet.`}</p> : reviewers.length ? reviewers.map(reviewer => <label key={reviewer.id} className="flex min-h-11 items-center gap-3 text-sm text-ink">
            <input type="checkbox" checked={reviewerIds.includes(reviewer.id)} onChange={e => setReviewerIds(e.target.checked ? [...reviewerIds, reviewer.id] : reviewerIds.filter(id => id !== reviewer.id))} />{reviewer.label}</label>)
            : <p className="text-sm text-muted">{t`Nobody holds the review permission yet. Grant it under More › People › Team.`}</p>}</fieldset>
        <button className="desk-button justify-self-start" type="button" disabled={action.isPending || !reviewerIds.length || !Object.keys(selected).length}
          onClick={() => action.mutate({ suffix: '/application-review/assign/', body: { expected_version: configVersion,
            reviewer_ids: reviewerIds, subjects: Object.values(selected).map(s => s.cohort_id ? { cohort_id: s.cohort_id } : { application_id: s.application_id }) } })}>{t`Assign reviewers`}</button>
      </div></Card> : null}
      {applications.data?.results.map(application => <Card key={application.id}><div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex min-h-11 items-center gap-3 text-sm text-ink">{canManage ? <input type="checkbox" aria-label={t`Select ${ph({ alias: application.alias })}`} checked={Boolean(selected[key(application)])}
          disabled={!DECIDABLE.includes(application.state)} onChange={e => choose(application, e.target.checked)} /> : null}
          <span className="font-semibold">{application.alias}</span>{application.cohort_id ? <span className="text-muted">{t`Team application`}</span> : null}</label>
        <span className="flex flex-wrap items-center gap-2">
          {selected[key(application)] ? <select className="desk-input" aria-label={t`Decision for ${ph({ alias: application.alias })}`} value={selected[key(application)].outcome}
            onChange={e => decideOne(key(application), e.target.value as DecisionOutcome)}>{OUTCOMES.map(value => <option key={value} value={value}>{outcomeLabel(value)}</option>)}</select> : null}
          <StatusBadge status={application.state} label={applicationStateLabel(application.state)} />
          {application.state === 'offered' && application.rsvp_due_at ? <span className="text-sm text-muted"><Trans>RSVP due <RelativeTime date={application.rsvp_due_at} inline /></Trans></span> : null}
        </span>
        <span className="flex flex-wrap gap-2">
          {application.review_id ? <button type="button" className="desk-button-primary" onClick={() => onReview(application.review_id!)}>{t`Open my review`}</button> : null}
          {onSelectApplication && application.state === 'offered' ? <button type="button" className="desk-button" onClick={() => onSelectApplication({ id: application.id, version: application.version, name: application.alias })}>{t`RSVP tools`}</button> : null}
          {canManage && application.draft_batch_id ? <button type="button" className="desk-button" onClick={() => setResumeBatchId(application.draft_batch_id!)}>{t`Resume private batch #${ph({ draftBatchId: application.draft_batch_id })}`}</button> : null}
        </span>
      </div>{application.answers.length ? <details><summary className="min-h-11 cursor-pointer py-3 text-sm font-semibold">{t`Answers of ${ph({ alias: application.alias })}`}</summary>
        {application.blind_notice ? <p className="text-sm text-muted">{application.blind_notice}</p> : null}<ApplicationAnswers application={application} /></details> : null}</Card>)}
      {canManage ? <DecisionBatchPanel resumeBatchId={resumeBatchId} eventId={eventId} selections={Object.values(selected).map(({ name: _name, ...decision }) => decision)}
        names={Object.entries(selected).map(([id, row]) => ({ key: id, outcome: row.outcome, name: row.name }))} onReleased={() => setSelected({})} /> : null}
    </> }} />
}

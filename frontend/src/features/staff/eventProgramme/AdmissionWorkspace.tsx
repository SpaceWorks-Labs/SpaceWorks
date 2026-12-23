import { LogoLoader } from "../../../components/LogoLoader";
import { ph, t } from "@lingui/core/macro";
import { useState } from 'react'
import { ErrorBlock, Pagination } from '../../../components/ui'
import { AdmissionPanel } from '../hackathonAdmission/AdmissionPanel'
import { ReviewWorkbench } from '../hackathonAdmission/ReviewWorkbench'
import { RsvpOverridePanel } from '../hackathonAdmission/RsvpOverridePanel'
import { useHackathonConfig } from '../hackathonAdmission/useAdmissionAdmin'
import { useEventStaffGrants } from '../eventStaffGrantsApi'
import type { StaffEvent } from '../eventsApi'
import { useSearchParams } from 'react-router-dom'
import { isRetryable } from "../../../lib/api/errors";

export function AdmissionWorkspace({ event, canManage }: { event: StaffEvent; canManage: boolean }) {
  const [page, setPage] = useState(1), [params, setParams] = useSearchParams()
  const config = useHackathonConfig(event.id, canManage)
  const grants = useEventStaffGrants({ kind: 'event', id: event.id }, page, canManage)
  const [subject, setSubject] = useState<{ id: number; version: number; name: string } | null>(null)
  const review = Number(params.get('applicationReview'))
  const openReview = (id: number | null) => setParams(previous => { const next = new URLSearchParams(previous); if (id) next.set('applicationReview', String(id)); else next.delete('applicationReview'); return next })
  if (review > 0) return <div className="grid gap-4"><button type="button" className="desk-button justify-self-start" onClick={() => openReview(null)}>{t`Back to applications`}</button><ReviewWorkbench eventId={event.id} reviewId={review} /></div>
  if (canManage && config.error) return <ErrorBlock error={config.error} onRetry={isRetryable(config.error) ? () => void config.refetch() : undefined} />
  if (canManage && !config.data) return <LogoLoader label={t`Loading admission settings…`} />
  return <div className="grid gap-5">
    <AdmissionPanel makerspaceId={event.makerspace_id} eventId={event.id} configVersion={config.data?.version ?? 0} canManage={canManage} reviewers={(grants.data?.results ?? [])
      .filter(row => row.permissions.includes('review_applications')).map(row => ({ id: row.user, label: row.user_name || t`Reviewer ${ph({ user: row.user })}` }))} onReview={openReview}
      onSelectApplication={canManage ? setSubject : undefined} />
    {grants.error ? <ErrorBlock error={grants.error} onRetry={isRetryable(grants.error) ? () => void grants.refetch() : undefined} /> : null}
    {/* Pages the eligible-reviewer list above, not the applications (those page inside the queue). */}
    {(grants.data?.count ?? 0) > 24 ? <nav aria-label={t`Reviewer pages`}><Pagination page={page} count={grants.data?.count ?? 0} pageSize={24} totalPages={Math.ceil((grants.data?.count ?? 0) / 24)} onChange={setPage} /></nav> : null}
    {subject ? <RsvpOverridePanel key={subject.id} eventId={event.id} applicationId={subject.id} version={subject.version} name={subject.name} /> : null}
  </div>
}

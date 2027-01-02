import { ph, t } from "@lingui/core/macro";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { useState } from 'react'
import { mentorLifecycleLabel } from '../lifecycleLabels'
import { ActionControl, Card, ErrorBlock, Pagination, StatusPill } from '../../../components/ui'
import { errorText, useProgrammeCommand, useProgrammeList } from '../../events/contributions/api'
import type { Aggregate, EventScope } from '../../events/contributions/types'
import { mentorTitle, teamTitle } from './mentorNames'
import { LogoLoader } from '../../../components/LogoLoader'

interface Mapping extends Aggregate { mentor_assignment_id: number; team_id: number; team_name?: string; mentor_name?: string }
/** G mounts with assignment-management authority after C2 route registration. */
export function MentorAssignmentLifecycle({ scope }: { scope: EventScope }) {
  const [page, setPage] = useState(1)
  const query = useProgrammeList<Mapping>(scope, 'admin', '/mentor-assignments/', page)
  useStepBackPage(query, page, setPage)
  const command = useProgrammeCommand(scope, 'admin')
  return <section aria-label={t`Assignment lifecycle`} className="grid gap-3"><h2 className="title-section">{t`Current team assignments`}</h2>
    {query.isPending ? <LogoLoader label={t`Loading assignments…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
    {command.error ? <p role="alert" className="text-danger">{errorText(command.error)}</p> : null}
    {query.data?.results.map(row => <Card key={row.id}><div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="font-semibold">{`${teamTitle(row)} · ${mentorTitle(row)}`}</h3><StatusPill label={mentorLifecycleLabel(row.state)} tone="neutral" /></div>
      <div className="flex gap-2">{(row.state === 'proposed' ? ['activate', 'end'] : row.state === 'active' ? ['end'] : []).map(action => <ActionControl key={action} action={{ label: action === 'activate' ? t`Activate assignment` : t`End assignment`, pending: command.isPending,
        ...(action === 'end' ? { confirm: { title: t`End this assignment?`, message: t`${ph({ mentor: mentorTitle(row) })} no longer looks after ${ph({ team: teamTitle(row) })}. You can assign a mentor again later.` } } : {}),
        onClick: () => command.mutate({ path: `/mentor-assignments/${row.id}/${action}/`, version: row.version }) }} />)}</div>
    </div></Card>)}
    <Pagination page={page} totalPages={Math.ceil((query.data?.count ?? 0) / 24)} onChange={setPage} />
  </section>
}

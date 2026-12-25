import { ph, t, plural } from "@lingui/core/macro";
import { formatTime } from "../../../lib/format";
import { formatEventDateTime } from "../formatEventDateTime";
import { useState } from 'react'
import { HandHeart, Clock3, GraduationCap } from 'lucide-react'
import { ListLayout } from '../../../components/layouts'
import { ActionControl, Card, StatusPill } from '../../../components/ui'
import { errorText, useProgrammeCommand, useProgrammeList } from './api'
import type { EventScope, Posting, RoleApplication, Signup } from './types'
import { contributionRoleLabel, contributionStateLabel, shiftActionLabel, shiftAttendanceLabel } from './labels'
import { isRetryable } from "../../../lib/api/errors";

export function ContributionsPage({ scope, onApply, onOpenApplication, onDesk }: {
  scope: EventScope; onApply: (posting: Posting) => void; onOpenApplication: (application: RoleApplication) => void
  onDesk?: (application: RoleApplication) => void
}) {
  const [tab, setTab] = useState('opportunities')
  const [page, setPage] = useState(1)
  const postings = useProgrammeList<Posting>(scope, 'member', '/role-postings/', page, false, tab === 'opportunities')
  const applications = useProgrammeList<RoleApplication>(scope, 'member', '/role-applications/', page, false, tab === 'applications')
  const shifts = useProgrammeList<Signup>(scope, 'member', '/shift-signups/', page, false, tab === 'shifts')
  const command = useProgrammeCommand(scope, 'member')
  const query = tab === 'opportunities' ? postings : tab === 'applications' ? applications : shifts
  const rows = query.data?.results ?? []
  return <ListLayout header={{ eyebrow: t`Make it happen`, title: t`Contribute`,
    subtitle: t`Share your time or experience. Find a role and follow your application here.` }}
    state={query.isPending ? { status: 'loading' } : query.isError ? { status: 'error', error: errorText(query.error), onRetry: isRetryable(query.error) ? () => { void query.refetch() } : undefined } : { status: 'ready' }}
    tabs={[{ key: 'opportunities', label: t`Roles needed` }, { key: 'applications', label: t`My applications` }, { key: 'shifts', label: t`My shifts` }]}
    activeTab={tab} onTabChange={key => { setTab(key); setPage(1) }} isEmpty={!rows.length}
    empty={{ message: tab === 'opportunities' ? t`No open roles right now. Check back closer to the event.` : t`Your applications and shifts will appear here.` }}
    pagination={{ page, pageSize: 24, count: query.data?.count ?? 0, onChange: setPage, query }}
    body={{ kind: 'rows', rows: <>
      {command.error ? <p role="alert" className="text-danger">{errorText(command.error)}</p> : null}
      {tab === 'opportunities' ? postings.data?.results.map(row => <Card key={row.id}>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 gap-3">{row.role === 'mentor' ? <GraduationCap aria-hidden="true" className="size-5 shrink-0 text-muted" /> : <HandHeart aria-hidden="true" className="size-5 shrink-0 text-muted" />}
            <div><h2 className="title-section">{row.title}</h2><p className="mt-1 text-sm text-muted">{row.description}</p></div></div>
          <ActionControl action={{ label: t`View role and apply`, onClick: () => onApply(row) }} />
        </div></Card>) : null}
      {tab === 'applications' ? applications.data?.results.map(row => <Card key={row.id}>
        <div className="flex flex-wrap items-center justify-between gap-4"><div><h2 className="title-section">{contributionRoleLabel(row.role)}</h2>
          <StatusPill label={contributionStateLabel(row.state)} tone={row.state === 'approved' ? 'success' : 'neutral'} /></div>
          <div className="flex flex-wrap gap-3"><ActionControl action={{ label: t`View application`, onClick: () => onOpenApplication(row) }} />
            {onDesk && row.state === 'approved' && row.entitlement_active && ['mentor', 'judge', 'sponsor_rep'].includes(row.role) ? <ActionControl action={{ label: t`Open assigned desk`, onClick: () => onDesk(row) }} /> : null}</div></div></Card>) : null}
      {tab === 'shifts' ? shifts.data?.results.map(row => <Card key={row.id}>
        <div className="flex flex-wrap items-center justify-between gap-4"><div><h2 className="title-section flex items-center gap-2"><Clock3 aria-hidden="true" className="size-5" />{row.shift_task || t`Volunteer shift`}</h2>
          {row.shift_starts_at && row.shift_ends_at ? <p className="text-sm text-muted">{formatEventDateTime(row.shift_starts_at, row.timezone_name)} – {formatTime(row.shift_ends_at, { timeStyle: "short", timeZone: row.timezone_name })}</p> : null}
          <p className="text-sm text-muted">{row.attendance ? shiftAttendanceLabel(row.attendance) : contributionStateLabel(row.state)}{row.verified_minutes !== null ? <>{" · "}{plural(ph({ verifiedMinutes: row.verified_minutes }), { one: "# verified minute", other: "# verified minutes" })}</> : null}</p></div>
          <div className="flex flex-wrap gap-2">{row.allowed_actions.map(action => <ActionControl key={action} action={{
            label: shiftActionLabel(action), pending: command.isPending,
            confirm: action === 'withdraw' ? { title: t`Withdraw from shift?`, message: t`Your place can be offered to another volunteer.` } : undefined,
            onClick: () => command.mutate({ path: `/shift-signups/${row.id}/${action}/`, version: row.version }),
          }} />)}</div></div></Card>) : null}
    </> }} />
}

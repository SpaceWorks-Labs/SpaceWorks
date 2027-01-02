import { formatTime } from "../../../lib/format";
import { formatEventDateTime } from "../formatEventDateTime";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from 'react'
import { ListLayout } from '../../../components/layouts'
import { ActionControl, Card } from '../../../components/ui'
import { errorText, useProgrammeCommand, useProgrammeList } from './api'
import type { EventScope, RoleApplication, Shift } from './types'
import { contributionStateLabel } from "./labels"
import { isRetryable } from "../../../lib/api/errors";

export function ShiftBrowser({ scope, assignments }: { scope: EventScope; assignments: RoleApplication[] }) {
  const [page, setPage] = useState(1)
  const query = useProgrammeList<Shift>(scope, 'member', '/shifts/', page)
  const command = useProgrammeCommand(scope, 'member')
  return <ListLayout header={{ title: t`Volunteer shifts`, subtitle: t`Choose a duty that fits your availability. Overlapping approved duties cannot be booked.` }}
    state={query.isPending ? { status: 'loading' } : query.isError ? { status: 'error', error: errorText(query.error), onRetry: isRetryable(query.error) ? () => { void query.refetch() } : undefined } : { status: 'ready' }}
    isEmpty={!query.data?.results.length} empty={{ message: t`No shifts are open yet.` }}
    pagination={{ page, pageSize: 24, count: query.data?.count ?? 0, onChange: setPage, query }}
    body={{ kind: 'rows', rows: <>{command.error ? <p role="alert" className="text-danger">{errorText(command.error)}</p> : null}
      {query.data?.results.map(row => {
        const assignment = assignments.find(x => x.posting_id === row.posting_id && ['approved', 'applied'].includes(x.state))
        const signupState = row.signup ? contributionStateLabel(row.signup.state) : null
        return <Card key={row.id}><div className="flex flex-wrap items-center justify-between gap-4"><div>
          <h2 className="title-section">{row.task}</h2><p className="text-sm text-muted">{formatEventDateTime(row.starts_at, row.timezone_name)} – {formatTime(row.ends_at, { timeStyle: "short", timeZone: row.timezone_name })}</p>
          <p className="text-sm text-muted">{row.zone ? <>{row.zone}{" · "}</> : null}{row.available === null ? t`Places available` : plural(ph({ available: row.available }), { one: '# place available', other: '# places available' })}</p>
          {signupState ? <p className="mt-2 text-sm">{t`Your signup: ${signupState}`}</p> : null}</div>
          {!row.signup ? <ActionControl action={{ label: t`Apply to shift`, pending: command.isPending,
            disabled: !assignment, disabledReason: !assignment ? t`Apply to this volunteer role first.` : undefined,
            onClick: () => { if (assignment) command.mutate({ path: `/shifts/${row.id}/apply/`, version: row.version, fields: { role_assignment_id: assignment.id } }) } }} /> : null}
        </div></Card>
      })}</> }} />
}

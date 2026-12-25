import { useEventDateTime } from "../../events/EventTimeInput";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ListLayout } from "../../../components/layouts";
import type { EventScope } from "../../events/stagedForms/privateQueries";
import { useNow } from "../../events/stagedForms/useNow";
import { stageDueState } from "../../events/stagedForms/StageForms";
import { useManagedAssignments } from "./api";
import { AssignmentActionDialog } from "./AssignmentActionDialog";
import type { AssignmentAction, ManagedAssignment } from "./types";
import { isRetryable } from "../../../lib/api/errors";
// Words for the assignment actions the server allows (never the raw action code).
const ASSIGNMENT_ACTION_LABELS = () => ({ extend: t`Extend`, reopen: t`Reopen`, cancel: t`Cancel`, reassign: t`Reassign` });
// The due state in words (`stageDueState` answers the raw state).
const dueStateLabel = (state: string) => ({ scheduled: t`Scheduled`, open: t`Open`, overdue: t`Overdue`, completed: t`Completed`,
  cancelled: t`Cancelled` } as Record<string, string>)[state] ?? state.replace(/_/g, " ");

export function StageAssignments({ scope, onResponse }: { scope: EventScope; onResponse: (responseId: number, finance: boolean) => void }) {
  const dateTime = useEventDateTime();
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<{ assignment: ManagedAssignment; action: AssignmentAction } | null>(null);
  const query = useManagedAssignments(scope, page);
  const now = useNow();
  return <ListLayout header={{ title: t`Stage completion`, subtitle: t`Review due states and manage individual assignments.` }}
    state={{ status: query.isPending ? "loading" : query.error ? "error" : "ready", error: isRetryable(query.error) ? (t`Assignments could not be loaded.`) : (query.error instanceof Error ? query.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(query.error) ? () => void query.refetch() : undefined }}
    isEmpty={query.data?.count === 0} empty={{ message: t`No assignments have been activated.` }} pagination={{ page, pageSize: 24, count: query.data?.count ?? 0, onChange: setPage, query }}
    body={{ kind: "rows", rows: query.data?.results.map(row => <article key={row.id} className="grid gap-3 rounded-2xl border border-line bg-panel p-5">
      <h2 className="title-section">{row.title}</h2><p>{row.owner_label} · {dueStateLabel(stageDueState(row, now))} · {row.required ? t`Required` : t`Optional`}</p>
      <p><time dateTime={row.due_at}>{t`Due ${ph({ dueAt: dateTime(row.due_at) })}`}</time>{" · "}{t`Pinned revision ID ${ph({ pinnedFormRevisionId: row.pinned_form_revision_id })}`}</p>
      <div className="flex flex-wrap gap-3">
        {row.organizer_detail_available ? <button type="button" className="desk-button" onClick={() => onResponse(row.response_id, false)}>{t`View disclosed answers`}</button> : null}
        {row.finance_detail_available ? <button type="button" className="desk-button" onClick={() => onResponse(row.response_id, true)}>{t`View finance answers`}</button> : null}
        {(["extend", "reopen", "cancel", "reassign"] as const).map(action => row.allowed_actions?.includes(action) ? <button type="button" key={action} className="desk-button" onClick={() => setSelected({ assignment: row, action })}>{ASSIGNMENT_ACTION_LABELS()[action]}</button> : null)}
      </div></article>) }}
    detail={selected && !query.error ? <AssignmentActionDialog key={`${selected.assignment.id}:${selected.action}`} scope={scope} {...selected} onClose={() => setSelected(null)} /> : null} />;
}

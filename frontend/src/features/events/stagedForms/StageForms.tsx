import { formatList } from "../../../lib/format";
import { formatEventDateTime } from "../formatEventDateTime";
import { LogoLoader } from "../../../components/LogoLoader";
import { t, ph } from "@lingui/core/macro";
import { useState } from "react";
import { ListLayout } from "../../../components/layouts";
import { stageKey, stagePath, useStageAssignments } from "./api";
import { usePrivateQuery } from "./privateQueries";
import { StageForm } from "./StageForm";
import type { StageScope, StageAssignment } from "./types";
import { useNow } from "./useNow";
import { stageAssignmentStateLabel, stageBlockedActionLabel } from "./labels";
import { isRetryable } from "../../../lib/api/errors";

export function stageDueState(assignment: StageAssignment, now = Date.now()) {
  if (["completed", "cancelled"].includes(assignment.state)) return assignment.state;
  if (now >= Date.parse(assignment.due_at)) return "overdue";
  return now < Date.parse(assignment.opens_at) ? "scheduled" : "open";
}
export function StageForms({ scope, onOpen }: { scope: StageScope; onOpen: (responseId: number) => void }) {
  const [page, setPage] = useState(1);
  const query = useStageAssignments(scope, page);
  const now = useNow();
  return <ListLayout header={{ eyebrow: t`Your event`, title: t`Stage forms`, subtitle: t`Complete the forms opened for your participation.` }}
    state={{ status: query.isPending ? "loading" : query.error ? "error" : "ready", error: isRetryable(query.error) ? (t`Forms could not be loaded.`) : (query.error instanceof Error ? query.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined }}
    isEmpty={query.data?.count === 0} empty={{ message: t`You have no stage forms to complete.` }}
    pagination={{ page, pageSize: 24, count: query.data?.count ?? 0, onChange: setPage, query }}
    body={{ kind: "rows", rows: query.data?.results.map(row => <article key={row.id} className="grid gap-3 rounded-2xl border border-line bg-panel p-5">
      <h2 className="font-semibold">{row.title}</h2><p>{stageAssignmentStateLabel(stageDueState(row, now))} · {row.required ? t`Required` : t`Optional`}</p>
      <p className="text-sm text-muted"><time dateTime={row.due_at}>{t`Due ${ph({ dateTime: formatEventDateTime(row.due_at, row.timezone_name) })}`}</time></p>
      {row.blocked_actions.length ? <p className="text-sm">{t`Required before: ${ph({ actions: formatList(row.blocked_actions.map(stageBlockedActionLabel)) })}.`}</p> : null}
      <button className="desk-button min-h-11" type="button" onClick={() => onOpen(row.response_id)}>{t`Open ${ph({ title: row.title })}`}</button>
    </article>) }} />;
}

export function LinkedStageForm({ scope, stageFormId, backHref }: {
  scope: StageScope; stageFormId: number; backHref: string;
}) {
  const query = usePrivateQuery<{ id?: number }>([...stageKey(scope), "context", stageFormId],
    `${stagePath(scope)}/stage-forms/${stageFormId}/context/`);
  return <div className="grid gap-4">
    <a className="desk-button justify-self-start" href={backHref}>{t`Back to stage forms`}</a>
    {query.isPending ? <LogoLoader label={t`Loading form…`} />
      : !query.error && query.data?.id ? <StageForm scope={scope} responseId={query.data.id} />
      : <><p role="alert">{t`This form could not be opened.`}</p>
        {query.error && isRetryable(query.error) ? <button type="button" className="desk-button justify-self-start"
          onClick={() => void query.refetch()}>{t`Retry`}</button> : null}</>}
  </div>;
}

import { formatEventDateTime } from "../formatEventDateTime";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { FormPageLayout } from "../../../components/layouts";
import { Field } from "../../../components/ui/Field";
import { reimbursementPath, useApplicantCommand, useReimbursement } from "./api";
import { commandError } from "../stagedForms/privateQueries";
import { useUnsavedChanges } from "../stagedForms/UnsavedChanges";
import { useNow } from "../stagedForms/useNow";
import { latestDecision } from "./labels";
import type { ReimbursementScope } from "./types";
import { isRetryable } from "../../../lib/api/errors";
export function ReimbursementAppeal({ scope, onDirtyChange, backHref }: { scope: ReimbursementScope; onDirtyChange?: (dirty: boolean) => void; backHref?: string }) {
  const query = useReimbursement(scope);
  const mutation = useApplicantCommand(scope);
  const [statement, setStatement] = useState("");
  const now = useNow();
  useUnsavedChanges(Boolean(statement) && !mutation.isSuccess, onDirtyChange);
  const claim = query.data?.claim ?? null;
  const allowed = Boolean(claim?.allowed_actions.includes("appeal") && claim.appeal_due_at && now < Date.parse(claim.appeal_due_at));
  return <FormPageLayout header={{ title: t`Appeal your claim decision`, subtitle: claim?.appeal_due_at ? t`Due ${ph({ dateTime: formatEventDateTime(claim.appeal_due_at, query.data?.timezone_name) })}` : undefined }}
    back={backHref ? { label: t`Back to travel support`, href: backHref } : undefined}
    state={{ status: query.isPending ? "loading" : query.error ? "error" : "ready", error: isRetryable(query.error) ? (t`The claim could not be loaded.`) : (query.error instanceof Error ? query.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(query.error) ? () => void query.refetch() : undefined }}
    submit={{ label: t`Submit appeal`, pending: mutation.isPending, disabled: !allowed || mutation.isSuccess || !statement.trim(), disabledReason: !allowed ? t`An appeal is unavailable or its deadline has passed.` : mutation.isSuccess ? t`Your appeal was submitted.` : t`Write your statement first.`, onClick: () => {
      if (claim) mutation.mutate({ path: `${reimbursementPath(scope)}claim/appeal/`, body: { expected_version: claim.version, current_revision: claim.current_revision, statement: statement.trim() } });
    } }} form={<div className="grid gap-4"><p>{latestDecision(claim)?.reason}</p><p>{t`You may appeal once within the stated deadline. An appeal cannot increase the cap of your accepted award.`}</p>
      <Field label={t`Appeal statement`}><textarea className="desk-input" rows={6} required maxLength={5000} value={statement} onChange={event => setStatement(event.target.value)} disabled={!allowed || mutation.isPending || mutation.isSuccess} /></Field>
      {mutation.error ? <p role="alert">{commandError(mutation.error)}</p> : null}
      <p role="status" className={!mutation.error && mutation.isSuccess ? undefined : "sr-only"}>{!mutation.error && mutation.isSuccess ? t`Your appeal was submitted.` : ""}</p></div>} />;
}

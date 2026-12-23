import { t } from "@lingui/core/macro";
import { useState } from "react";
import { FormPageLayout } from "../../../components/layouts";
import { PageHeader } from "../../../components/ui";
import { ReimbursementRequestFields } from "./RequestFields";
import { requestPayload, requestState } from "./requestPayload";
import { reimbursementPath, useApplicantCommand, useReimbursement } from "./api";
import { useUnsavedChanges } from "../stagedForms/UnsavedChanges";
import { commandError } from "../stagedForms/privateQueries";
import type { ReimbursementOverview, ReimbursementScope } from "./types";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";

export function ReimbursementRequest({ scope, onDirtyChange, backHref }: { scope: ReimbursementScope; onDirtyChange?: (dirty: boolean) => void; backHref?: string }) {
  const query = useReimbursement(scope);
  const [submitted, setSubmitted] = useState(false);
  const back = backHref ? { label: t`Back to travel support`, href: backHref } : undefined;
  // Decision 588: only an outage offers Retry; a refusal keeps its explanation and the way back to travel support.
  if (!query.data) return query.error ? <div className="grid justify-items-start gap-2"><p role="alert">{commandError(query.error)}</p>
    {isRetryable(query.error) ? <button type="button" className="desk-button" onClick={() => void query.refetch()}>{t`Retry`}</button> : null}
    {backHref ? <a className="desk-button" href={backHref}>{t`Back to travel support`}</a> : null}</div>
    : <LogoLoader label={t`Loading support request…`} size={48} className="min-h-16 py-3" />;
  const closed = submitted || !query.data.available || !query.data.request_context;
  // line-web-02-r6 F1 (WCAG 4.1.3): the status node is mounted with the editor, so "Your request was submitted." is announced.
  return <div className={closed ? "grid gap-4" : undefined}>
    {closed ? <PageHeader title={t`Request reimbursement support`} back={back} /> : null}
    <p role="status" className={submitted ? undefined : "sr-only"}>{submitted ? t`Your request was submitted.` : null}</p>
    {submitted ? null : closed ? <p>{t`Travel support is unavailable for this event.`}</p>
      : <RequestEditor key={query.data.request?.version ?? 0} scope={scope} overview={query.data} onDirtyChange={onDirtyChange}
        backHref={backHref} onSubmitted={() => setSubmitted(true)} />}
  </div>;
}
function RequestEditor({ scope, overview, onDirtyChange, backHref, onSubmitted }: {
  scope: ReimbursementScope; overview: ReimbursementOverview; onDirtyChange?: (dirty: boolean) => void;
  backHref?: string; onSubmitted: () => void;
}) {
  const context = overview.request_context!;
  const [value, setValue] = useState(() => requestState(overview.request?.submission));
  const [distance, setDistance] = useState(overview.request?.submission?.distance_km ?? "");
  const [consent, setConsent] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const mutation = useApplicantCommand(scope);
  useUnsavedChanges(dirty, onDirtyChange);
  const canSubmit = overview.allowed_actions.includes("submit_request");
  return <FormPageLayout header={{ eyebrow: t`Travel support`, title: t`Request reimbursement support` }} state={{ status: "ready" }}
    back={backHref ? { label: t`Back to travel support`, href: backHref } : undefined}
    submit={{ label: t`Submit support request`, pending: mutation.isPending, disabled: !canSubmit,
      disabledReason: overview.request?.state === "requested" ? t`Your request was submitted.` : t`Requests are closed for your current participation.`, onClick: () => {
      try { const reimbursement_request = requestPayload(context, value, consent, distance); setError("");
        void mutation.mutateAsync({ path: `${reimbursementPath(scope)}request/submit/`, body: { expected_version: overview.request?.version ?? 0, reimbursement_request } })
          .then(() => { setDirty(false); onSubmitted(); }, () => {});
      } catch (failure) { setError(failure instanceof Error ? failure.message : t`Check your request.`); }
    } }} form={<div className="grid gap-5"><fieldset disabled={!canSubmit || mutation.isPending} className="min-w-0"><ReimbursementRequestFields context={context} value={value}
      onChange={next => { setValue(next); setDirty(true); }} distance={distance} onDistanceChange={next => { setDistance(next); setDirty(true); }}
      consent={consent} onConsentChange={next => { setConsent(next); setDirty(true); }} /></fieldset>
      {error || mutation.error ? <p role="alert">{error || commandError(mutation.error)}</p> : null}</div>} />;
}

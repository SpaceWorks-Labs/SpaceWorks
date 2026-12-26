import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Callout, ErrorBlock, ErrorText } from "../../components/ui";
import { LogoLoader } from "../../components/LogoLoader";
import { StructuredApiError } from "../../lib/api";
import { formatDateTime } from "../../lib/format";
import { ApplicationFormFields } from "./ApplicationFormFields";
import { customAnswerErrors, validateCustomAnswers, type CustomAnswers } from "../forms/customFormTypes";
import { admissionForm, admissionKeys, completeAdmissionForm } from "./membershipAdmissionApi";
import { filledOnly, UnsavedWork } from "../../lib/unsavedWork";

const REFUSALS: Record<string, () => string> = {
  membership_form_overdue: () => t`The time to complete this form has passed. Send a new request to join.`,
  membership_form_not_due: () => t`Your form is not waiting for you any more.`,
};

function savedAnswers(answers: { answers: { id: string; value: unknown }[] } | null | undefined): CustomAnswers {
  return Object.fromEntries((answers?.answers ?? []).map((answer) => [answer.id, answer.value])) as CustomAnswers;
}

/**
 * Decision 975, the applicant's side of request-first: staff accepted the request, so the membership form is now due.
 * The form is the schema the request was made with (staff-only questions removed). Sending it puts the request
 * back in the review queue, or activates the membership when an automatic decision applies.
 */
export function AdmissionFormStep({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const form = useQuery({ queryKey: admissionKeys.form(makerspaceId), queryFn: () => admissionForm(makerspaceId) });
  const [answers, setAnswers] = useState<CustomAnswers | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const send = useMutation({
    mutationFn: (value: CustomAnswers) => completeAdmissionForm(makerspaceId, value),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ["member"] }); },
  });
  if (form.isPending) return <LogoLoader label={t`Loading your form…`} size={48} className="min-h-16 py-3" />;
  if (form.isError || !form.data) return <ErrorBlock error={form.error} onRetry={form.error instanceof StructuredApiError && form.error.status === 429 ? undefined : () => void form.refetch()} />;
  const current = answers ?? savedAnswers(form.data.answers);
  const body = send.error instanceof StructuredApiError ? send.error.body : null;
  const refusal = send.error instanceof StructuredApiError ? REFUSALS[send.error.code ?? ""]?.() : undefined;
  const submit = () => {
    if (send.isPending) return;
    const next = validateCustomAnswers(form.data.schema, current);
    setErrors(next);
    if (!Object.keys(next).length) send.mutate(current);
  };
  const due = form.data.form_due_at;
  return <div className="mt-3 grid gap-4">
    <UnsavedWork dirty={form.data.editable && !send.isSuccess && answers !== null && JSON.stringify(filledOnly(answers)) !== JSON.stringify(filledOnly(savedAnswers(form.data.answers)))} />
    <Callout size="panel" tone="success" lead={t`Your request was accepted.`}
      body={due ? t`Please complete your membership form by ${ph({ due: formatDateTime(due) })}.` : t`Please complete your membership form.`} />
    {form.data.editable ? <form className="grid gap-4" aria-label={t`Complete your membership form`} onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <ApplicationFormFields makerspaceId={makerspaceId} scope={{ requestId: form.data.request_id }} schema={form.data.schema} answers={current} onChange={setAnswers} disabled={send.isPending}
        errors={{ ...errors, ...customAnswerErrors(body?.application_answers) }} />
      <button className="desk-button-brand w-full sm:w-fit" type="submit" disabled={send.isPending}>{send.isPending ? t`Sending…` : t`Send my form`}</button>
    </form> : null}
    {refusal ? <ErrorText message={refusal} /> : <ErrorBlock error={send.error} onRetry={send.error instanceof StructuredApiError && send.error.status === 429 ? undefined : submit} />}
  </div>;
}

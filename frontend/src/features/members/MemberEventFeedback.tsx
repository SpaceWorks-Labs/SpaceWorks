import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorBlock, ErrorText, Field } from "../../components/ui";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { isRetryable, placeFieldErrors, StructuredApiError } from "../../lib/api/errors";
import { memberRequest } from "../../lib/api";
import { EventFeedbackFields } from "../events/programme/EventFeedbackFields";
import { customAnswerErrors, validateCustomAnswers, type CustomAnswers, type CustomFormQuestion } from "../forms/customFormTypes";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { requireUrl, safeStorageUrl } from "../../lib/urlSafety";
import { anyFilled, startDownload, useUnsavedWork } from "../../lib/unsavedWork";

type Form = {
  survey: { title: string; questions: CustomFormQuestion[] };
  requires_auth: boolean;
  certificate: { id: number; status: string; revision: number; kind_title?: string } | null;
};

export function MemberEventFeedback({ makerspaceId, makerspaceSlug, registrationId, feedbackPath, certificate }: {
  makerspaceId: number;
  makerspaceSlug: string;
  registrationId: number;
  feedbackPath: string | null;
  certificate: { id: number; status: string; revision: number; kind_title?: string } | null;
}) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [answers, setAnswers] = useState<CustomAnswers>({});
  const [email, setEmail] = useState("");
  useUnsavedWork(open && (email !== "" || anyFilled(answers)));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const form = useQuery({
    queryKey: ["member", makerspaceSlug, "event-feedback", registrationId],
    queryFn: () => memberRequest<Form>(feedbackPath!),
    enabled: open && Boolean(feedbackPath),
  });
  const submit = useMutation({
    mutationFn: () => memberRequest(feedbackPath!, {
      method: "POST", body: JSON.stringify({ answers, ...(form.data?.requires_auth ? { email } : {}) }),
    }),
    onSuccess: async () => {
      setAnswers({});
      setEmail("");
      setErrors({});
      await client.invalidateQueries({ queryKey: ["member"] });
      await form.refetch();
    },
  });
  const download = useMutation({
    mutationFn: (certificateId: number) => memberRequest<{ url: string }>(`/member/makerspaces/${makerspaceId}/event-certificates/${certificateId}/download/`),
    onSuccess: async (result) => {
      await client.invalidateQueries({ queryKey: ["member", makerspaceSlug, "activity"] });
      startDownload(requireUrl(safeStorageUrl(result.url), t`The download address is invalid.`));
    },
  });

  const body = submit.error instanceof StructuredApiError ? submit.error.body : null;
  const answerErrors = customAnswerErrors(body?.answers);
  const fields = placeFieldErrors(submit.error, [
    ...(form.data?.requires_auth ? ["email"] : []), ...(Object.keys(answerErrors).length ? ["answers"] : []),
  ]);
  const submitFeedback = () => {
    if (submit.isPending || !form.data) return;
    const next = validateCustomAnswers(form.data.survey.questions, answers);
    setErrors(next);
    if (!Object.keys(next).length) submit.mutate();
  };
  // The space names its certificate kinds: its title is used as written, never re-cased into a sentence (screens-05 F25).
  const kindTitle = certificate?.kind_title;
  return <div className="mt-2 grid gap-2">
    <div className="flex flex-wrap gap-2">
      {feedbackPath ? <button className="desk-button-ghost" type="button" aria-expanded={open} onClick={() => setOpen((value) => !value)}>{open ? t`Close feedback` : t`Leave feedback`}</button> : null}
      {certificate?.status === "active" ? <button className="desk-button-ghost" type="button" disabled={download.isPending} onClick={() => download.mutate(certificate.id)}>{kindTitle ? t`Download: ${ph({ kindTitle })}` : t`Download certificate`}</button> : null}
      {certificate?.status === "pending" ? <button className="desk-button-ghost" type="button" disabled={download.isPending} onClick={() => download.mutate(certificate.id)}>{kindTitle ? t`Prepare: ${ph({ kindTitle })}` : t`Prepare certificate`}</button> : null}
      {certificate?.status === "failed" ? <button className="desk-button-ghost" type="button" disabled={download.isPending} onClick={() => download.mutate(certificate.id)}>{kindTitle ? t`Retry: ${ph({ kindTitle })}` : t`Retry certificate`}</button> : null}
      {certificate?.status === "revoked" ? <span className="text-xs text-danger">{kindTitle ? t`${ph({ kindTitle })}: withdrawn.` : t`This certificate was withdrawn.`}</span> : null}
    </div>
    {open && form.isLoading ? <LogoLoader label={t`Loading feedback form…`} size={48} className="min-h-16 py-3" /> : null}
    {open && !form.error && form.data ? <form className="mt-2 grid gap-4 rounded-lg border border-line p-3" onSubmit={(event) => { event.preventDefault(); submitFeedback(); }}>
      <h3 className="title-section">{form.data.survey.title}</h3>
      <EventFeedbackFields schema={form.data.survey.questions} answers={answers} onChange={setAnswers} errors={{ ...errors, ...answerErrors }} />
      {form.data.requires_auth ? <Field label={t`Registration email`} error={fields.on("email")}><input className="desk-input" type="email" required value={email} onChange={(event) => setEmail(event.target.value)} /></Field> : null}
      <button className="desk-button-primary" type="submit" disabled={submit.isPending}>{submit.isPending ? <><BoxArt size={16} mono />{t`Submitting…`}</> : t`Submit feedback`}</button>
      {submit.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`Feedback recorded.`}</LiveStatus> : null}
    </form> : null}
    {open ? <ErrorBlock error={form.error}
      onRetry={form.error instanceof StructuredApiError && form.error.status === 429 ? undefined : () => void form.refetch()} /> : null}
    {open && fields.general ? <ErrorText message={fields.general} onRetry={!form.error && isRetryable(submit.error) && !(submit.error instanceof StructuredApiError && submit.error.status === 429) ? submitFeedback : undefined} /> : null}
    <ErrorBlock error={download.error} onRetry={certificate && certificate.status !== "revoked"
      && !(download.error instanceof StructuredApiError && download.error.status === 429) ? () => download.mutate(certificate.id) : undefined} />
  </div>;
}

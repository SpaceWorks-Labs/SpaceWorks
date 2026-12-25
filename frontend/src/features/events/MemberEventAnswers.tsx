import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ErrorBlock } from "../../components/ui";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { StructuredApiError, memberRequest } from "../../lib/api";
import { isRetryable } from "../../lib/api/errors";
import { hasQuestions } from "../forms/customFormTypes";
import { EditAnswersDialog } from "./EditAnswersDialog";
import { readEditableAnswers } from "./registrationAnswers";

/** The member's own answers on their ticket page: read them, and correct them until the event starts, or until an approval. */
export function MemberEventAnswers({ makerspaceId, registrationId, status }: { makerspaceId: number; registrationId: number; status: string }) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [saved, setSaved] = useState(false);
  const path = `/member/makerspaces/${makerspaceId}/event-registrations/${registrationId}/answers/`;
  const key = ["event-registration-answers", "member", registrationId];
  const answers = useQuery({
    queryKey: key, queryFn: async () => readEditableAnswers(await memberRequest<unknown>(path)),
    enabled: ["pending_approval", "registered", "waitlisted"].includes(status), retry: false,
    // Private answers do not stay in memory after the page is left.
    gcTime: 0,
  });
  const save = useMutation({
    mutationFn: async (request: Record<string, unknown>) => readEditableAnswers(await memberRequest<unknown>(path, { method: "PATCH", body: JSON.stringify(request) })),
    onSuccess: next => { client.setQueryData(key, next); setOpen(false); setSaved(true); },
    // Approved while the form was open: the page then says whom to ask.
    onError: error => { if (error instanceof StructuredApiError && error.body.code === "answers_closed") void answers.refetch(); },
  });
  if (answers.error && isRetryable(answers.error) && !answers.data) return <ErrorBlock error={answers.error} resource={t`your answers`} onRetry={() => { void answers.refetch(); }} />;
  if (answers.data?.closed_by_approval) return <p className="text-sm text-muted">{t`The organisers have decided on your registration, so you can't change your answers here any more. To correct something, ask ${ph({ organiserName: answers.data.organiser_name })}.`}</p>;
  if (!answers.data?.can_edit || !hasQuestions(answers.data.form)) return null;
  return <div className="grid gap-2">
    <button className="desk-button" type="button" onClick={() => { save.reset(); setSaved(false); setOpen(true); }}>{t`Change my answers`}</button>
    {saved ? <LiveStatus className="text-sm text-success-ink">{t`Your answers are saved.`}</LiveStatus> : null}
    {open ? <EditAnswersDialog title={t`Change my answers`} data={answers.data} error={save.error} errorText={save.error?.message ?? ""}
      pending={save.isPending} onSave={request => save.mutate(request)} onClose={() => setOpen(false)} /> : null}
  </div>;
}

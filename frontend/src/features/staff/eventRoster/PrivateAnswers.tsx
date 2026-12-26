import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { createPortal } from "react-dom";

import { ErrorBlock, Modal } from "../../../components/ui";
import { LogoLoader } from "../../../components/LogoLoader";
import type { BookingPrivateAnswers, MembershipRequestPrivateAnswers, RegistrationPrivateAnswers } from "../../../generated/api";
import { staffRequest } from "../../../lib/api";
import { CustomAnswersView } from "../../forms/CustomAnswersView";
import type { CustomAnswerSnapshotV2 } from "../../forms/customFormTypes";

type PrivateAnswer = CustomAnswerSnapshotV2["answers"][number];

const isAnswer = (value: unknown): value is PrivateAnswer => typeof value === "object" && value !== null
  && "id" in value && "label" in value && "type" in value && "value" in value;

/** Read field by field, so an answer in another shape is an error and never an empty list. */
export function readPrivateAnswers(answer: unknown): PrivateAnswer[] {
  if (typeof answer === "object" && answer !== null && "answers" in answer && Array.isArray(answer.answers) && answer.answers.every(isAnswer)) return answer.answers;
  throw new Error(t`The answers could not be read.`);
}

const READ = {
  registration: (id: string) => staffRequest<RegistrationPrivateAnswers>(`/admin/event-registrations/${id}/private-answers/`),
  booking: (id: string) => staffRequest<BookingPrivateAnswers>(`/admin/bookings/${id}/private-answers/`),
  application: (id: string) => staffRequest<MembershipRequestPrivateAnswers>(`/admin/membership-requests/${id}/private-answers`),
};

/** Decision 2329: a list only says that private answers exist. Finance staff open them here, one person at a time,
 * and each look is recorded. */
export function PrivateAnswers({ row, name, kind = "registration" }: { row: object; name: string; kind?: keyof typeof READ }) {
  const [open, setOpen] = useState(false);
  const id = "registration_id" in row ? row.registration_id : "id" in row ? row.id : null;
  const state = "private_answers" in row ? row.private_answers : "none";
  const answers = useQuery({
    queryKey: ["private-answers", kind, id], enabled: open,
    queryFn: async () => readPrivateAnswers(await READ[kind](String(id))),
    // Not kept after the window closes, and never asked twice for one look: each request is a line in the audit log.
    gcTime: 0, staleTime: Infinity, retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false,
  });
  if (state === "stored") return <p className="text-xs text-muted">{t`Has private answers. Staff with finance access can read them.`}</p>;
  if (state !== "readable") return null;
  return <>
    <button className="desk-button" type="button" aria-label={t`Read the private answers of ${ph({ name })}`} onClick={() => setOpen(true)}>{t`Private answers`}</button>
    {open ? createPortal(<Modal open title={t`Private answers: ${ph({ name })}`} onClose={() => setOpen(false)}>
      <p className="mb-3 text-sm text-muted">{t`Only you and finance staff can read these. Opening them is recorded.`}</p>
      {answers.isLoading ? <LogoLoader size={48} className="min-h-16 py-3" /> : null}
      {answers.error ? <ErrorBlock error={answers.error} resource={t`the answers`} onRetry={() => { void answers.refetch(); }} /> : null}
      {answers.data ? <CustomAnswersView viewer="finance" snapshot={{ version: 2, form_id: "", form_revision: 0, answers: answers.data }} /> : null}
    </Modal>, document.body) : null}
  </>;
}

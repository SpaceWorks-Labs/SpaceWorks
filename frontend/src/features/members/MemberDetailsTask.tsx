import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { BoxArt } from "../../components/BoxSpinner";
import { StructuredApiError } from "../../lib/api";
import { CustomFormFields } from "../forms/CustomFormFields";
import { customAnswerErrors, validateCustomAnswers, type CustomAnswers } from "../forms/customFormTypes";
import type { Answers, FieldErrors } from "../forms/types";
import { detailsKey, saveDetails, type MemberDetailsStatus } from "./memberDetailsApi";
import { renewalKey } from "./memberRenewalApi";

/**
 * The "complete your details" task: the space's CURRENT join form, pre-filled with what is already on file. The
 * server validates it like the join form itself; this checks the required questions first so the member sees them at
 * once. Saving refreshes the status (the banner goes away) and the renewal status (a held renewal can open).
 */
export function MemberDetailsTask({ makerspaceId, status, onDone }: { makerspaceId: number; status: MemberDetailsStatus; onDone?: () => void }) {
  const client = useQueryClient();
  const [answers, setAnswers] = useState<CustomAnswers>(() => status.answers as CustomAnswers);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const send = useMutation({
    mutationFn: () => saveDetails(makerspaceId, answers),
    onSuccess: (next) => {
      client.setQueryData(detailsKey(makerspaceId), next);
      void client.invalidateQueries({ queryKey: renewalKey(makerspaceId) });
      onDone?.();
    },
  });
  const body = send.error instanceof StructuredApiError ? send.error.body : null;
  const schema = status.application_schema;
  const fieldErrors = { ...errors, ...customAnswerErrors(body?.answers ?? body?.custom_answers) };
  const submit = () => {
    const found = validateCustomAnswers(status.application_schema, answers);
    setErrors(found);
    if (!Object.keys(found).length) send.mutate();
  };
  return <form className="grid gap-3" aria-label={t`Complete your details`} onSubmit={(event) => { event.preventDefault(); submit(); }}>
    {status.blocking ? <p role="status" className="text-sm font-semibold text-ink">{t`This makerspace needs these details before you carry on.`}</p> : null}
    <p className="text-sm text-muted">{t`Check your answers and fill in anything new. You can change them later.`}</p>
    {schema && !Array.isArray(schema) ? <CustomFormFields schema={schema} answers={answers as Answers} onChange={(next) => setAnswers(next as CustomAnswers)}
      disabled={send.isPending} errors={fieldErrors as FieldErrors} /> : null}
    {schema && Array.isArray(schema) ? <CustomFormFields schema={schema} answers={answers as CustomAnswers} onChange={setAnswers}
      disabled={send.isPending} errors={fieldErrors} /> : null}
    <div><button className="desk-button-brand" type="submit" disabled={send.isPending}>
      {send.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save my details`}</button></div>
    {send.error ? <p role="alert" className="text-sm text-danger">{send.error.message}</p> : null}
  </form>;
}

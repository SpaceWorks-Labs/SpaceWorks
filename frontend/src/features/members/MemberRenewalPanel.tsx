import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { BoxArt } from "../../components/BoxSpinner";
import { Callout, ErrorText, ErrorBlock, Field } from "../../components/ui";
import { StructuredApiError } from "../../lib/api";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { CustomFormFields } from "../forms/CustomFormFields";
import { customAnswerErrors, validateCustomAnswers, type CustomAnswers } from "../forms/customFormTypes";
import { confirmRenewal, ownRenewal, renewalKey, uploadRenewalPhoto } from "./memberRenewalApi";
import { MEMBER_PHOTO_MAX_BYTES } from "./memberCard/api";
import { photoConsentText } from "./memberCard/photoConsentVersion";
import { anyFilled, useUnsavedForm } from "../../lib/unsavedWork";

/**
 * What the member's renewal still needs: waiting for staff, re-confirm details or a photo, the plan they renew
 * into, and (for a plan paid in hand) the instructions. Renders nothing when there is nothing to show.
 */
export function MemberRenewalPanel({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const status = useQuery({ queryKey: renewalKey(makerspaceId), queryFn: () => ownRenewal(makerspaceId), retry: false });
  const [answers, setAnswers] = useState<CustomAnswers>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [photo, setPhoto] = useState<File | null>(null);
  const [photoError, setPhotoError] = useState("");
  const [consent, setConsent] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const sent = useUnsavedForm([anyFilled(answers) ? answers : {}, photo?.name]);
  const send = useMutation({
    mutationFn: async () => confirmRenewal(makerspaceId, {
      ...(data?.asks_answers ? { answers } : {}),
      ...(data?.asks_photo && photo ? { photo: await uploadRenewalPhoto(makerspaceId, photo) } : {}),
    }),
    onSuccess: (next) => client.setQueryData(renewalKey(makerspaceId), next),
  });
  const data = status.data;
  if (status.error) return isRetryable(status.error) ? <ErrorBlock error={status.error} onRetry={() => void status.refetch()} /> : null;
  if (!data) return null;
  const hand = data.payment_mode === "hand_only" && data.payment_instructions && data.renewal_payment_id !== null;
  const into = data.target_plan_name !== data.plan_name;
  const asks = data.asks_answers || data.asks_photo;
  if (!hand && !into && !asks && !data.ask_staff && !data.waiting_for && !data.details_incomplete) return null;
  const submit = () => {
    if (send.isPending) return;
    const next = data.asks_answers ? validateCustomAnswers(data.application_schema, answers) : {};
    const noPhoto = data.asks_photo && (!photo || !consent) ? t`Add a current photo and agree to its storage.` : null;
    setErrors(next);
    setProblem(noPhoto);
    if (!Object.keys(next).length && !noPhoto) send.mutate(undefined, { onSuccess: sent });
  };
  const body = send.error instanceof StructuredApiError ? send.error.body : null;
  const answerErrors = customAnswerErrors(body?.answers);
  const fields = placeFieldErrors(send.error, [
    ...(data.asks_photo ? ["photo", "content_type", "size"] : []), ...(Object.keys(answerErrors).length ? ["answers"] : []),
  ]);
  return <section className="grid gap-3" aria-label={t`Your renewal`}>
    {data.waiting_for === "staff_approval" ? <Callout size="panel" tone="warn" lead={t`Your renewal is waiting for the team.`} body={t`They approve each renewal of ${ph({ planName: data.plan_name })}. You will be told when it opens.`} /> : null}
    {data.ask_staff ? <Callout size="panel" tone="warn" lead={t`Ask staff to renew your membership.`} body={t`They will open your next term.`} /> : null}
    {data.details_incomplete ? <Callout size="panel" tone="warn" lead={t`Complete your details to renew.`} body={t`Your renewal opens once the details your makerspace asks for are on file.`} /> : null}
    {into ? <p className="text-sm text-muted">{t`When you renew, you move from ${ph({ planName: data.plan_name })} to ${ph({ targetPlanName: data.target_plan_name })}.`}</p> : null}
    {hand ? <div className="rounded-md border border-line p-3"><h3 className="font-semibold">{t`How to pay`}</h3>
      <p className="mt-1 whitespace-pre-line text-sm">{data.payment_instructions}</p>
      <p className="mt-2 text-sm text-muted">{t`After you have paid, say so on your payments page and the team will confirm it.`}</p></div> : null}
    {asks ? <form className="grid gap-3" aria-label={t`Confirm your details to renew`} onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <p className="text-sm text-muted">{t`Your plan asks you to confirm your details before it renews.`}</p>
      {data.asks_answers && data.application_schema ? <CustomFormFields schema={data.application_schema} answers={answers} onChange={setAnswers}
        disabled={send.isPending} errors={{ ...errors, ...answerErrors }} /> : null}
      {data.asks_photo ? <div className="grid gap-2">
        <Field label={t`Current photo`} error={photoError || fields.on("photo") || fields.on("content_type") || fields.on("size")}><input type="file" accept="image/jpeg,image/png,image/webp" onChange={event => {
          const file = event.target.files?.[0];
          const invalid = !file ? "" : !["image/jpeg", "image/png", "image/webp"].includes(file.type) ? t`Choose a JPEG, PNG or WebP photo.`
            : file.size > MEMBER_PHOTO_MAX_BYTES ? t`This photo is larger than 8 MB. Choose a smaller one.` : "";
          setPhoto(invalid ? null : file ?? null); setPhotoError(invalid);
          if (invalid) event.target.value = "";
        }} /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />{photoConsentText("renewal")}</label>
      </div> : null}
      {problem ? <p role="alert" className="text-sm text-danger">{problem}</p> : null}
      <div><button className="desk-button-brand" type="submit" disabled={send.isPending}>{send.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : t`Confirm my details`}</button></div>
      <ErrorText message={fields.general} onRetry={isRetryable(send.error) ? submit : undefined} />
    </form> : null}
  </section>;
}

import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { Field } from "../../components/ui";
import { donationsApi, giveFieldErrors } from "./donationsApi";
import { localDateIn } from "../../lib/format";
import { useUnsavedWork } from "../../lib/unsavedWork";

/** "I've paid": a guest tells the space they paid offline (UPI reference); staff confirm or reject it. */
export function GuestPaidClaim({ token, timeZone, onClaimed }: { token: string; timeZone?: string; onClaimed?: () => void }) {
  const [reference, setReference] = useState("");
  // The space's calendar date, which the server checks against: a giver further east is already in tomorrow (decision 2236).
  const [paidOn, setPaidOn] = useState(() => localDateIn(timeZone));
  const claim = useMutation({ mutationFn: () => donationsApi.claim(token, { reference, paid_on: paidOn }), onSuccess: () => onClaimed?.() });
  useUnsavedWork(Boolean(reference) && !claim.isSuccess);
  const errors = giveFieldErrors(claim.error, ["reference", "paid_on"]);
  // line-web-02-r7 F1 (WCAG 2.2 SC 4.1.3): the status node is child 0 and exists, empty and sr-only, before "Tell the
  // space". The thanks that replaces the form is then a change inside a live region, so it is announced once.
  return <>
    <p role="status" className={claim.isSuccess ? "text-sm" : "sr-only"}>
      {claim.isSuccess ? t`Thanks. The space will confirm your payment and send your receipt.` : null}</p>
    {claim.isSuccess ? null : <form className="grid gap-3" aria-label={t`Tell the space you paid`} onSubmit={event => { event.preventDefault(); claim.mutate(); }}>
      <h3 className="title-section">{t`Already paid?`}</h3>
      <div className="flex flex-wrap items-end gap-2">
        <Field label={t`Transaction reference (UTR)`} error={errors.on("reference")}><input className="desk-input min-h-11" required maxLength={64} value={reference}
            onChange={event => setReference(event.target.value)} /></Field>
        <Field label={t`Paid on`} error={errors.on("paid_on")}><input className="desk-input min-h-11" type="date" required max={localDateIn(timeZone)} value={paidOn}
            onChange={event => setPaidOn(event.target.value)} /></Field>
        <button type="submit" className="desk-button min-h-11" disabled={claim.isPending}>{t`Tell the space`}</button>
      </div>
      {errors.general ? <p role="alert" className="text-sm text-danger">{errors.general}</p> : null}
    </form>}
  </>;
}

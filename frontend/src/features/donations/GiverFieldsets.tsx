import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { Field } from "../../components/ui";
import { formatList } from "../../lib/format";
import { donationsApi, giveFieldErrors, type GiverFields } from "./donationsApi";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Change = (patch: Partial<GiverFields>) => void;

/** A guest names themselves and proves their email with the one-time code (the #80 machinery). */
export function GuestIdentity({ slug, value, onChange, errorOn }: { slug: string; value: GiverFields; onChange: Change;
  /** The give refusal for one of these inputs, if any. */ errorOn?: (field: string) => string | undefined }) {
  const [sentTo, setSentTo] = useState("");
  const send = useMutation({
    mutationFn: () => donationsApi.sendCode(slug, value.donor_email ?? ""),
    onSuccess: () => setSentTo(value.donor_email ?? ""),
  });
  const sendErrors = giveFieldErrors(send.error, ["donor_email"]);
  return <fieldset className="grid gap-3">
    <legend className="text-sm font-semibold text-ink">{t`About you`}</legend>
    <p className="text-sm text-muted">{t`Giving without an account? We email you a code so nobody can give in your name.`}</p>
    <Field label={t`Your name`}><input className="desk-input" required maxLength={200} autoComplete="name"
      value={value.donor_name ?? ""} onChange={event => onChange({ donor_name: event.target.value })} /></Field>
    <Field label={t`Email`} error={sendErrors.on("donor_email") ?? errorOn?.("donor_email")}><input className="desk-input" type="email" required autoComplete="email"
      value={value.donor_email ?? ""} onChange={event => onChange({ donor_email: event.target.value })} /></Field>
    <button type="button" className="desk-button justify-self-start" disabled={!value.donor_email || send.isPending}
      onClick={() => send.mutate()}>{send.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : sentTo ? t`Send a new code` : t`Email me a code`}</button>
    {sentTo ? <LiveStatus className="text-sm text-muted">{t`If ${sentTo} can receive mail, a code is on its way.`}</LiveStatus> : null}
    {sendErrors.general ? <p role="alert" className="text-sm text-danger">{sendErrors.general}</p> : null}
    {sentTo ? <Field label={t`Code from the email`} error={errorOn?.("email_code")}><input className="desk-input tabular-nums" required inputMode="numeric"
      autoComplete="one-time-code" maxLength={12} value={value.email_code ?? ""}
      onChange={event => onChange({ email_code: event.target.value })} /></Field> : null}
  </fieldset>;
}

/**
 * A tax receipt (decision 242(m)): shown only where the space is a non-profit with a valid registration.
 * India 80G asks for the giver's PAN and postal address once one is wanted; other schemes ask for nothing more.
 */
export function TaxReceiptFields({ registration, schemes = [], needsPan = true, value, onChange, errorOn }: {
  registration: string; schemes?: string[]; needsPan?: boolean; value: GiverFields; onChange: Change;
  errorOn?: (field: string) => string | undefined;
}) {
  // One message per case with named parts; schemes as a locale list (line-web-02-r2 F7, P2-F21).
  const schemeList = formatList(schemes, "unit");
  const under = schemes.length && registration ? t`${schemeList}, registration ${registration}`
    : registration ? t`registration ${registration}` : schemeList;
  return <fieldset className="grid gap-3">
    <legend className="text-sm font-semibold text-ink">{t`Tax receipt`}</legend>
    <label className="flex min-h-11 items-center gap-2 text-sm">
      <input type="checkbox" checked={Boolean(value.wants_tax_receipt)}
        onChange={event => onChange({ wants_tax_receipt: event.target.checked })} />
      {under ? t`I'd like a tax receipt (${under})` : t`I'd like a tax receipt`}
    </label>
    {value.wants_tax_receipt && needsPan ? <>
      <Field label="PAN" error={errorOn?.("donor_pan")} hint={t`Stored encrypted. Only the last four characters are ever shown back.`}>
        <input className="desk-input uppercase tabular-nums" required maxLength={12} autoComplete="off" spellCheck={false}
          value={value.donor_pan ?? ""} onChange={event => onChange({ donor_pan: event.target.value })} /></Field>
      <Field label={t`Postal address`} error={errorOn?.("donor_address")}><textarea className="desk-input" required maxLength={500} rows={3}
        autoComplete="street-address" value={value.donor_address ?? ""}
        onChange={event => onChange({ donor_address: event.target.value })} /></Field>
    </> : null}
  </fieldset>;
}

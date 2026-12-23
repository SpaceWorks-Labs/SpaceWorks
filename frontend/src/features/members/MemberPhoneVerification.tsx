import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { memberRequest } from "../../lib/api";
import { ErrorText, Field } from "../../components/ui";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";

// Uses the existing authenticated phone-link OTP flow; verification never grants consent.
export function MemberPhoneVerification() {
  const client = useQueryClient();
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [sentTo, setSentTo] = useState("");
  const start = useMutation({ mutationFn: () => memberRequest<{ detail: string }>("/auth/phone/link/start", {
    method: "POST", body: JSON.stringify({ phone }),
  }), onSuccess: () => { setSentTo(phone); setCode(""); confirm.reset(); } });
  const confirm = useMutation({ mutationFn: () => memberRequest<{ phone_e164: string; verified: boolean }>("/auth/phone/link/confirm", {
    method: "POST", body: JSON.stringify({ phone: sentTo, code }),
  }), onSuccess: () => { setPhone(""); setCode(""); setSentTo(""); return client.invalidateQueries({ queryKey: ["notify-contract"] }); } });
  const pending = start.isPending || confirm.isPending;
  const send = () => { if (!pending) { confirm.reset(); start.mutate(); } };
  const check = () => { if (!pending && sentTo) confirm.mutate(); };
  const error = start.error || confirm.error;
  const fields = placeFieldErrors(error, sentTo ? ["phone", "code"] : ["phone"]);
  return <section id="phone-verification" className="desk-panel grid gap-3 p-5">
    <h2 className="title-panel">{t`Verify your phone`}</h2>
    <p className="text-sm text-muted">{t`Link your own number using a verification code, then choose SMS consent under Channels. WhatsApp needs its own connection proof.`}</p>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); send(); }}>
      <Field label={t`Phone number (E.164)`} error={fields.on("phone")}><input className="desk-input" type="tel" autoComplete="tel" maxLength={32} value={phone} disabled={pending} required pattern="\+[1-9][0-9]{7,14}"
        onChange={event => { setPhone(event.target.value); setSentTo(""); start.reset(); confirm.reset(); }} /></Field>
      <button className="desk-button w-fit" disabled={pending}>{start.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : t`Send verification code`}</button>
    </form>
    {sentTo ? <form className="grid gap-3" onSubmit={event => { event.preventDefault(); check(); }}>
      <LiveStatus className="text-sm">{t`Verification code sent.`}</LiveStatus>
      <Field label={t`Verification code`} error={fields.on("code")}><input className="desk-input" inputMode="numeric" autoComplete="one-time-code" minLength={6} maxLength={6} pattern="[0-9]{6}" required value={code} disabled={pending} onChange={event => { setCode(event.target.value); confirm.reset(); }} /></Field>
      <button className="desk-button-brand w-fit" disabled={pending}>{confirm.isPending ? <><BoxArt size={16} mono />{t`Verifying…`}</> : t`Verify phone`}</button>
    </form> : null}
    {fields.general ? <ErrorText message={fields.general} onRetry={isRetryable(error) ? (start.error ? send : check) : undefined} /> : null}
    {confirm.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`Phone verified. Choose your messaging consent next.`}</LiveStatus> : null}
  </section>;
}

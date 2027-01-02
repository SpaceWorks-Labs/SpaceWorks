import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { memberRequest } from "../../lib/api";
import { ErrorText, Field } from "../../components/ui";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";

// Uses the existing authenticated phone-link OTP flow; verification never grants consent.
const PHONE = /^\+[1-9][0-9]{7,14}$/;
/** People type numbers with spaces, dashes and brackets; the server takes only the digits after "+". */
const compact = (phone: string) => phone.replace(/[\s().-]/g, "");

export function MemberPhoneVerification() {
  const client = useQueryClient();
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [sentTo, setSentTo] = useState("");
  const [badFormat, setBadFormat] = useState(false);
  const start = useMutation({ mutationFn: () => memberRequest<{ detail: string }>("/auth/phone/link/start", {
    method: "POST", body: JSON.stringify({ phone: compact(phone) }),
  }), onSuccess: () => { setSentTo(compact(phone)); setCode(""); confirm.reset(); } });
  const confirm = useMutation({ mutationFn: () => memberRequest<{ phone_e164: string; verified: boolean }>("/auth/phone/link/confirm", {
    method: "POST", body: JSON.stringify({ phone: sentTo, code }),
  }), onSuccess: () => { setPhone(""); setCode(""); setSentTo(""); return client.invalidateQueries({ queryKey: ["notify-contract"] }); } });
  const pending = start.isPending || confirm.isPending;
  const send = () => {
    if (pending) return;
    if (!PHONE.test(compact(phone))) { setBadFormat(true); return; }
    confirm.reset(); start.mutate();
  };
  const check = () => { if (!pending && sentTo) confirm.mutate(); };
  const error = start.error || confirm.error;
  const fields = placeFieldErrors(error, sentTo ? ["phone", "code"] : ["phone"]);
  return <section id="phone-verification" className="desk-panel grid gap-3 p-5">
    <h2 className="title-panel">{t`Verify your phone`}</h2>
    <p className="text-sm text-muted">{t`Link your own number using a verification code, then choose SMS consent under Channels. WhatsApp needs its own connection proof.`}</p>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); send(); }}>
      <Field label={t`Phone number`} hint={t`Include the country code, for example +91 98470 12345.`}
        error={badFormat ? t`Start with + and your country code, then the number.` : fields.on("phone")}><input className="desk-input" type="tel" autoComplete="tel" maxLength={32} value={phone} disabled={pending} required
        onChange={event => { setPhone(event.target.value); setBadFormat(false); setSentTo(""); start.reset(); confirm.reset(); }} /></Field>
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

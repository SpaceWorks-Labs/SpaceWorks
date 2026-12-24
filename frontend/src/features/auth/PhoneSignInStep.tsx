import { ph, plural, t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Field } from "../../components/ui/Field";
import { useTurnstileGate } from "../../components/auth/useTurnstileGate";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { placeFieldErrors, StructuredApiError } from "../../lib/api/errors";
import type { PasswordLoginResponse } from "../../lib/api";
import { AuthStepCard } from "./AuthStepCard";
import { isMfaChallenge, type MfaChallenge } from "./mfaApi";
import { confirmPhoneLogin, PHONE_RESEND_SECONDS, startPhoneCode } from "./phoneAuthApi";
import { useResendCooldown } from "./useResendCooldown";
import { LiveStatus } from "../../components/ui/LiveStatus";

/**
 * Phone sign-in: number -> six-digit code -> member session. Rendered by the member sign-in
 * panel only when `/config` carries `phone_login` (the backend omits it when SMS is not
 * configured, the login-method switch is off, or member accounts are off). The server answers
 * every "send code" identically, so an unknown number looks like a known one; "Send a new code"
 * is therefore throttled here by a countdown, not by the server's answer.
 */
export function PhoneSignInStep({ onSignedIn, onMfaChallenge, onBack, embedded = false, eyebrow, turnstileSiteKey }: {
  onSignedIn: (result: PasswordLoginResponse) => void;
  onMfaChallenge: (challenge: MfaChallenge) => void;
  onBack: () => void;
  embedded?: boolean;
  eyebrow?: string;
  turnstileSiteKey?: string;
}) {
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [notice, setNotice] = useState("");
  const cooldown = useResendCooldown(PHONE_RESEND_SECONDS);
  const captchaStep = useRef<"send" | "confirm">("send");
  const send = useMutation({
    mutationFn: (token?: string) => startPhoneCode(phone.trim(), token),
    // Cleared first, so "send again" announces the new code's notice even when its words are the same (aud-a11y-r2 F11).
    onMutate: () => setNotice(""),
    onSuccess: result => { setSent(true); setNotice(result.detail); cooldown.restart(); captcha.reset(); },
    onError: error => { captchaStep.current = "send"; if (!captcha.catchError(error)) captcha.reset(); },
  });
  const confirm = useMutation({
    mutationFn: (token?: string) => confirmPhoneLogin(phone.trim(), code.trim(), token),
    onSuccess: result => {
      captcha.reset();
      if (isMfaChallenge(result)) onMfaChallenge(result); else onSignedIn(result);
    },
    onError: error => { captchaStep.current = "confirm"; if (!captcha.catchError(error)) captcha.reset(); },
  });
  const captcha = useTurnstileGate(turnstileSiteKey, token => {
    if (send.isPending || confirm.isPending) return;
    if (captchaStep.current === "confirm") confirm.mutate(token); else send.mutate(token);
  });
  const failure = (!captcha.slot && (confirm.error ?? send.error)) || null;
  const errors = placeFieldErrors(failure, ["phone", "code"], authErrorMessage(failure, t`Unable to continue.`));
  const badProof = failure === confirm.error && failure instanceof StructuredApiError && failure.status === 400
    && failure.code === "invalid" && Boolean(failure.detail);
  const canSend = phone.trim().length >= 6 && !send.isPending && !confirm.isPending;
  const canConfirm = sent && /^\d{6}$/.test(code.trim()) && !confirm.isPending && !send.isPending;
  const submit = () => { if (sent) { if (canConfirm) confirm.mutate(undefined); } else if (canSend) send.mutate(undefined); };
  return <AuthStepCard embedded={embedded} eyebrow={eyebrow} state={{ status: "ready" }}
    media={{ icon: "ShieldCheck", tone: "accent" }} title={t`Sign in with your phone`}
    body={sent ? t`Enter the six-digit code we texted you.` : t`Enter the number on your account and we will text you a code. Include the country code, for example +44.`}
    primary={{
      label: sent ? t`Sign in` : t`Send code`,
      pending: sent ? confirm.isPending : send.isPending,
      pendingLabel: t`Please wait…`,
      disabled: sent ? !canConfirm : !canSend,
      disabledReason: sent ? t`Enter the six-digit code.` : t`Enter your phone number.`,
      onClick: () => (document.getElementById("phone-sign-in-form") as HTMLFormElement)?.requestSubmit(),
    }}
    escape={{ label: t`Use another sign-in method`, onClick: onBack }}
    content={<form id="phone-sign-in-form" className="grid gap-4" onSubmit={event => { event.preventDefault(); submit(); }}>
      <Field label={t`Phone number`} error={errors.on("phone")}>
        <input className="desk-input w-full" type="tel" inputMode="tel" autoComplete="tel" maxLength={32}
          value={phone} disabled={sent} onChange={event => setPhone(event.target.value)} required />
      </Field>
      {sent ? <>
        <Field label={t`Sign-in code`} error={errors.on("code")}>
          <input className="desk-input w-full" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
            value={code} onChange={event => setCode(event.target.value.replace(/\D/g, ""))} required
          aria-invalid={badProof || undefined} aria-describedby={badProof ? "phone-sign-in-error" : undefined} />
        </Field>
        <button type="button" className="desk-button min-h-11" disabled={cooldown.left > 0 || send.isPending || confirm.isPending}
          onClick={() => send.mutate(undefined)}>
          {cooldown.left > 0 ? plural(ph({ cooldownLeft: cooldown.left }), { one: "Send a new code in # second", other: "Send a new code in # seconds" }) : t`Send a new code`}
        </button>
        <button type="button" className="desk-button min-h-11 border-transparent underline" disabled={send.isPending || confirm.isPending} onClick={() => { setSent(false); setCode(""); setNotice(""); captcha.reset(); confirm.reset(); send.reset(); }}>
          {t`Change the number`}
        </button>
      </> : null}
      {captcha.slot}
      {notice && sent ? <LiveStatus className="text-sm text-success-ink">{notice}</LiveStatus> : null}
      {errors.general ? <p id="phone-sign-in-error" role="alert" className="text-sm text-danger">{errors.general}</p> : null}
      <button type="submit" hidden aria-hidden="true" tabIndex={-1} />
    </form>} />;
}

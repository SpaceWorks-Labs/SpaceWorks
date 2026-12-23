import { ph, plural, t } from "@lingui/core/macro";
import { useState, type ReactNode } from "react";
import { useMutation } from "@tanstack/react-query";
import { CenteredCardLayout } from "../../components/layouts";
import { Field } from "../../components/ui/Field";
import { authErrorMessage, captchaChallenge } from "../../lib/api/authErrorCopy";
import { placeFieldErrors, StructuredApiError } from "../../lib/api/errors";
import { useRefusalCaptcha } from "./useRefusalCaptcha";
import { PasswordInput } from "./PasswordInput";
import { PHONE_RESEND_SECONDS, restoreByPhone, startPhoneCode } from "./phoneAuthApi";
import { useResendCooldown } from "./useResendCooldown";
import { LiveStatus } from "../../components/ui/LiveStatus";

/**
 * Restore an archived phone-only account. The code comes from the same `phone/login/start`
 * endpoint as sign-in (the server sends a restore code instead of a login code for an archived
 * account), and is redeemed with a new password at `account/restore/phone`.
 */
export function AccountRestorePhone({ footer }: { footer: ReactNode }) {
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [sent, setSent] = useState(false);
  const cooldown = useResendCooldown(PHONE_RESEND_SECONDS);
  // UIUX-AUDIT-1.0.0 (UX-A): phone/login/start is a CAPTCHA route; a refusal asking for the check shows it and resends.
  const send = useMutation({ mutationFn: (captchaToken?: string) => startPhoneCode(phone.trim(), captchaToken),
    onSuccess: () => { captcha.reset(); setSent(true); cooldown.restart(); }, onError: (error) => { if (!captcha.catchError(error)) captcha.reset(); } });
  const captcha = useRefusalCaptcha((token) => { if (!send.isPending && !restore.isPending) send.mutate(token); });
  const restore = useMutation({ mutationFn: () => restoreByPhone(phone.trim(), code.trim(), password), onSuccess: () => setPassword("") });
  const canSend = phone.trim().length >= 6 && !send.isPending;
  const canRestore = sent && /^\d{6}$/.test(code.trim()) && password.length > 0 && !restore.isPending && !send.isPending;
  const failure = restore.error ?? (captchaChallenge(send.error) ? null : send.error);
  const errors = placeFieldErrors(failure, ["new_password", "phone", "code"], authErrorMessage(failure, t`Unable to continue.`));
  const invalidProof = restore.error instanceof StructuredApiError && restore.error.status === 400
    && restore.error.code === "invalid" && Boolean(restore.error.detail);
  return <CenteredCardLayout state={{ status: "ready" }} title={t`Restore your account`} media={{ icon: "User", tone: "accent" }}
    body={restore.isSuccess ? <LiveStatus>{restore.data.detail}</LiveStatus>
      : t`Enter the phone number on your archived account. We text a code, then you choose a new password. Previous memberships, sessions and device access remain revoked.`}
    primary={restore.isSuccess ? { label: t`Return to sign-in`, href: "/member" } : {
      label: sent ? t`Restore account` : t`Send code`, pending: sent ? restore.isPending : send.isPending, pendingLabel: t`Please wait…`,
      disabled: sent ? !canRestore : !canSend,
      disabledReason: sent ? t`Enter the six-digit code and a new password.` : t`Enter your phone number.`,
      onClick: () => (document.getElementById("account-restore-phone-form") as HTMLFormElement)?.requestSubmit(),
    }}
    escape={restore.isSuccess ? undefined : { label: t`Return to sign-in`, href: "/member" }}
    footer={restore.isSuccess ? undefined : footer}
    content={!restore.isSuccess ? <form id="account-restore-phone-form" className="grid gap-4" onSubmit={event => {
      event.preventDefault();
      if (sent) { if (canRestore) restore.mutate(); } else if (canSend) send.mutate(undefined);
    }}>
      <Field label={t`Phone number`} error={errors.on("phone")}>
        <input className="desk-input w-full" type="tel" inputMode="tel" autoComplete="tel" maxLength={32} value={phone} disabled={sent} onChange={event => setPhone(event.target.value)} required />
      </Field>
      {sent ? <>
        <button type="button" className="desk-button-ghost min-h-11 justify-self-start" disabled={send.isPending || restore.isPending}
          onClick={() => { setSent(false); setCode(""); setPassword(""); captcha.reset(); send.reset(); restore.reset(); }}>
          {t`Change number`}
        </button>
        <Field label={t`Six-digit code`} error={errors.on("code")}>
          <input className="desk-input w-full" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={event => setCode(event.target.value.replace(/\D/g, ""))} required
          aria-invalid={invalidProof || undefined} aria-describedby={invalidProof ? "account-restore-phone-error" : undefined} />
        </Field>
        <Field label={t`New password`} error={errors.on("new_password")}><PasswordInput autoComplete="new-password" required maxLength={128} value={password} onChange={event => setPassword(event.target.value)} /></Field>
        <button type="button" className="desk-button min-h-11" disabled={cooldown.left > 0 || send.isPending || restore.isPending} onClick={() => send.mutate(undefined)}>
          {cooldown.left > 0 ? plural(ph({ cooldownLeft: cooldown.left }), { one: "Send a new code in # second", other: "Send a new code in # seconds" }) : t`Send a new code`}
        </button>
        <LiveStatus className="text-sm text-muted">{t`If that number belongs to an archived account, a code is on its way.`}</LiveStatus>
      </> : null}
      {captcha.slot}
      {errors.general ? <p id="account-restore-phone-error" role="alert" className="text-sm text-danger">{errors.general}</p> : null}
      <button type="submit" hidden aria-hidden="true" tabIndex={-1} />
    </form> : undefined} />;
}

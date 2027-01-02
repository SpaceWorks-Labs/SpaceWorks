import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ErrorText, Field, Modal } from "../../components/ui";
import { setReauthenticationHandler } from "../../lib/api/reauthentication";
import { confirmSocialFactor, reauthenticationKey, reauthenticationSessionKey, reauthenticationStatus, requestEnrollmentEmail, verifyIdentity, type ReauthenticationResult } from "./reauthenticationApi";
import { reauthenticateSocial } from "./reauthenticationSocial";
import { Fingerprint } from "lucide-react";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { isRetryable } from "../../lib/api/errors";
import { reauthenticateWithPasskey } from "./passkeys/passkeyApi";
import { isPasskeyCancelled, passkeysSupported } from "./passkeys/webauthn";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { codeInputProps, RecoveryCodeSwitch, submittedCode } from "./reauthRecoveryCode";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { signInProviderName } from "./signInProviderName";
import { useSignInConfigQuery } from "./usePublicSignInConfig";

export function ReauthenticationDialog() {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState(false);
  const [notice, setNotice] = useState("");
  // After a provider sign-in on an MFA account the server holds the first factor against this token;
  // the code must go back with it (line-web-03-r3 F6), never to /auth/reauth on its own.
  const [factor, setFactor] = useState<{ token: string; required: NonNullable<ReauthenticationResult["factor_required"]> } | null>(null);
  const resolveRef = useRef<(verified: boolean) => void>(() => undefined);
  const client = useQueryClient();
  const finish = (verified: boolean) => {
    setOpen(false); setPassword(""); setCode(""); setRecovery(false); setNotice(""); setFactor(null);
    verify.reset(); social.reset(); email.reset(); passkey.reset();
    resolveRef.current(verified);
  };
  useEffect(() => {
    const remove = setReauthenticationHandler(() => new Promise<boolean>((resolve) => {
      resolveRef.current = resolve;
      setOpen(true);
      void client.invalidateQueries({ queryKey: reauthenticationKey });
    }));
    return () => { remove(); resolveRef.current(false); };
  }, [client]);
  const status = useQuery({ queryKey: reauthenticationSessionKey(), queryFn: reauthenticationStatus, enabled: open, retry: false });
  const data = status.data;
  const providerConfig = useSignInConfigQuery(open && Boolean(data?.providers.length)).data?.social_auth;
  // A recovery code backs up a first factor already proved: the password here, or the provider in
  // the factor step. It is never offered as the whole step-up (line-web-03-r3 F5).
  const recoveryAllowed = factor ? factor.required === "totp" : Boolean(data?.mfa_enabled && data.password_available);
  const usingRecovery = recovery && recoveryAllowed;
  const verify = useMutation({ mutationFn: () => factor
    ? confirmSocialFactor(factor.token, submittedCode(code, usingRecovery))
    : verifyIdentity(password, submittedCode(code, usingRecovery)), onSuccess: () => {
    void client.invalidateQueries({ queryKey: reauthenticationKey }); finish(true);
  } });
  const social = useMutation({ mutationFn: reauthenticateSocial, onMutate: () => {
    setFactor(null); setCode(""); setRecovery(false); setNotice(""); verify.reset();
  }, onSuccess: (result) => {
    if (result.verified) finish(true);
    else if (result.factor_required && result.factor_token) {
      setFactor({ token: result.factor_token, required: result.factor_required });
      setNotice(result.factor_required === "totp" ? t`That account is confirmed. Enter a new code from your authenticator app to finish.`
        : result.factor_required === "phone" ? t`Enter the verification code sent to your phone.` : t`Enter the verification code sent to your email.`);
    }
    void client.invalidateQueries({ queryKey: reauthenticationKey });
  } });
  // A passkey is a full step-up (possession plus user verification); a passkey-only account must use it.
  const passkey = useMutation({ mutationFn: reauthenticateWithPasskey, onSuccess: () => {
    void client.invalidateQueries({ queryKey: reauthenticationKey }); finish(true);
  } });
  const email = useMutation({ mutationFn: requestEnrollmentEmail, onSuccess: () => setNotice(t`Check your email. Open the link in this browser and set up your authenticator app, then come back and try this again. Nothing has changed yet.`) });
  const pending = verify.isPending || social.isPending || email.isPending || passkey.isPending;
  const error = status.error || verify.error || social.error || email.error || (isPasskeyCancelled(passkey.error) ? null : passkey.error);
  // A passkey-only account cannot confirm with a password alone (passkey_required), so it sees only the passkey.
  const passkeyOption = Boolean(data?.passkey_available) && passkeysSupported();
  return <Modal open={open} guardTyping={false} onClose={() => finish(false)} busy={pending} title={t`Confirm your identity`}
    footer={<div className="flex justify-end"><button type="button" className="desk-button w-full sm:w-auto" disabled={pending} onClick={() => finish(false)}>{t`Cancel`}</button></div>}>
    <div className="grid gap-4">
      <p className="text-sm text-muted">{t`Confirm it's you before changing sign-in details or permissions.`}</p>
      {status.isLoading ? <LogoLoader label={t`Loading verification options…`} size={48} className="min-h-16 py-3" /> : null}
      {passkeyOption ? <button type="button" className="desk-button-primary min-h-11 w-full gap-2" disabled={pending} onClick={() => passkey.mutate()}>
        <Fingerprint aria-hidden="true" size={20} />{passkey.isPending ? <><BoxArt size={16} mono />{t`Waiting for your passkey…`}</> : t`Use a passkey`}</button> : null}
      {data ? <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); if (!pending) verify.mutate(); }}>
        {factor ? <>
          <Field label={usingRecovery ? t`Recovery code` : factor.required === "totp" ? t`Authenticator code` : t`Verification code`}><input className="desk-input w-full" {...codeInputProps(usingRecovery)} value={code} onChange={(event) => setCode(event.target.value)} /></Field>
          {recoveryAllowed ? <RecoveryCodeSwitch recovery={usingRecovery} disabled={pending} onChange={(next) => { setRecovery(next); setCode(""); verify.reset(); }} /> : null}
          <button className="desk-button-primary w-full" disabled={pending}>{verify.isPending ? t`Verifying…` : t`Verify identity`}</button>
        </> : passkeyOption && !data.mfa_enabled ? null : <>
          {data.password_available ? <Field label={t`Current password`}><input className="desk-input w-full" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} /></Field> : null}
          {data.mfa_enabled ? <Field label={usingRecovery ? t`Recovery code` : t`Authenticator code`}><input className="desk-input w-full" {...codeInputProps(usingRecovery)} value={code} onChange={(event) => setCode(event.target.value)} /></Field> : null}
          {recoveryAllowed ? <RecoveryCodeSwitch recovery={usingRecovery} disabled={pending} onChange={(next) => { setRecovery(next); setCode(""); verify.reset(); }} /> : null}
          {data.password_available || data.mfa_enabled ? <button className={`${passkeyOption ? "desk-button" : "desk-button-primary"} w-full`} disabled={pending}>{verify.isPending ? t`Verifying…` : t`Verify identity`}</button> : passkeyOption ? null : <p className="text-sm text-muted">{t`Your account needs an authenticator app for this. We'll email you a link to set one up.`}</p>}
        </>}
        {data.providers.map((provider) => <button key={provider} type="button" className="desk-button w-full" disabled={pending} onClick={() => social.mutate(provider)}>{t`Verify with ${ph({ provider: signInProviderName(provider, providerConfig) })}`}</button>)}
        {!data.password_available && !data.mfa_enabled && !passkeyOption ? <button type="button" className="desk-button w-full" disabled={pending} onClick={() => email.mutate()}>{t`Email me a link to set up an authenticator app`}</button> : null}
      </form> : null}
      {notice ? <LiveStatus className="text-sm text-ink">{notice}</LiveStatus> : null}
      {error ? <ErrorText message={authErrorMessage(error)} onRetry={status.error && isRetryable(status.error) ? () => void status.refetch() : undefined} /> : null}
    </div>
  </Modal>;
}

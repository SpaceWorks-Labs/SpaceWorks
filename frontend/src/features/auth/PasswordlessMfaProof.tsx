import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ErrorText, Field } from "../../components/ui";
import { confirmSocialFactor, reauthenticationKey, reauthenticationSessionKey, reauthenticationStatus, requestEnrollmentEmail, type ReauthenticationResult } from "./reauthenticationApi";
import { reauthenticateSocial } from "./reauthenticationSocial";
import { LogoLoader } from "../../components/LogoLoader";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { isRetryable } from "../../lib/api/errors";
import { codeInputProps } from "./reauthRecoveryCode";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { signInProviderName } from "./signInProviderName";
import { useSignInConfigQuery } from "./usePublicSignInConfig";

export function PasswordlessMfaProof() {
  const client = useQueryClient();
  const [code, setCode] = useState("");
  // A provider sign-in that is not fresh asks for an emailed or SMS code; the code goes back with the
  // provider flow's own token (line-web-03-r4 F1). No authenticator exists yet, so no recovery code.
  const [factor, setFactor] = useState<{ token: string; required: NonNullable<ReauthenticationResult["factor_required"]> } | null>(null);
  const status = useQuery({ queryKey: reauthenticationSessionKey(), queryFn: reauthenticationStatus, retry: false });
  const providerConfig = useSignInConfigQuery(Boolean(status.data?.providers.length)).data?.social_auth;
  const confirm = useMutation({ mutationFn: (token: string) => confirmSocialFactor(token, code), onSuccess: () => {
    setFactor(null); setCode(""); void client.invalidateQueries({ queryKey: reauthenticationKey });
  } });
  const social = useMutation({ mutationFn: reauthenticateSocial, onMutate: () => {
    setFactor(null); setCode(""); confirm.reset();
  }, onSuccess: (result) => {
    if (!result.verified && result.factor_required && result.factor_token) setFactor({ token: result.factor_token, required: result.factor_required });
  } });
  const email = useMutation({ mutationFn: requestEnrollmentEmail });
  const error = status.error || social.error || email.error || confirm.error;
  const busy = social.isPending || email.isPending || confirm.isPending;
  const notice = factor?.required === "totp" ? t`That account is confirmed. Enter a new code from your authenticator app to finish.`
    : factor?.required === "phone" ? t`Enter the verification code sent to your phone.` : t`Enter the verification code sent to your email.`;
  return <section className="grid gap-3" aria-label={t`Confirm it's you`}>
    <p className="text-sm text-muted">{status.data && !status.data.providers.length ? t`Before you set up an authenticator app, confirm it's you. Open a link we email you in this browser.`
      : t`Before you set up an authenticator app, confirm it's you. Sign in again with a linked account, or open a link we email you in this browser.`}</p>
    {status.isLoading ? <LogoLoader label={t`Loading sign-in accounts…`} size={48} className="min-h-16 py-3" /> : null}
    <div className="grid gap-2">
      {status.data?.providers.map((provider) => <button key={provider} type="button" className="desk-button w-full" disabled={busy} onClick={() => social.mutate(provider)}>{t`Verify with ${ph({ provider: signInProviderName(provider, providerConfig) })}`}</button>)}
      <button type="button" className="desk-button w-full" disabled={busy} onClick={() => email.mutate()}>{t`Email me a link`}</button>
    </div>
    {factor ? <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); if (!busy) confirm.mutate(factor.token); }}>
      <LiveStatus className="text-sm text-ink">{notice}</LiveStatus>
      <Field label={t`Verification code`}><input className="desk-input w-full" {...codeInputProps(false)} value={code} onChange={(event) => setCode(event.target.value)} /></Field>
      <button className="desk-button-primary w-full" disabled={busy}>{confirm.isPending ? t`Verifying…` : t`Verify identity`}</button>
    </form> : null}
    {social.data?.verified || confirm.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`It's you. You can set up your authenticator app now.`}</LiveStatus> : null}
    {email.isSuccess ? <LiveStatus className="text-sm text-ink">{t`Check your email. Open the link in this browser, then come back here to set up your authenticator app.`}</LiveStatus> : null}
    {error ? <ErrorText message={authErrorMessage(error)} onRetry={status.error && isRetryable(status.error) ? () => void status.refetch() : undefined} /> : null}
  </section>;
}

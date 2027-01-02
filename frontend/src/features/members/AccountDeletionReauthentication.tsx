import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ErrorText, Field } from "../../components/ui";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { memberRequest, publicV1Request } from "../../lib/api";
import { signInProviderName } from "../auth/LinkedSignInList";
import type { SocialConfig } from "../auth/socialSdk";
import { reauthenticateMemberSocial } from "../auth/reauthenticationSocial";
import { reauthenticationKey, type ReauthenticationResult } from "../auth/reauthenticationApi";
import { deletionKey } from "./accountDeletionApi";
import { BoxArt } from "../../components/BoxSpinner";
import { codeInputProps, RecoveryCodeSwitch, submittedCode } from "../auth/reauthRecoveryCode";
import { LiveStatus } from "../../components/ui/LiveStatus";

const post = <T,>(path: string, body: object = {}) => memberRequest<T>(`/auth/reauth${path}`, { method: "POST", body: JSON.stringify(body) });

export function AccountDeletionReauthentication({ methods, onVerified }: { methods: string[]; onVerified: () => void }) {
  const [method, setMethod] = useState(methods[0] || "");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState(false);
  const [phoneToken, setPhoneToken] = useState("");
  const [factor, setFactor] = useState<ReauthenticationResult | null>(null);
  const client = useQueryClient();
  const config = useQuery({
    queryKey: ["public-config", "social-auth"], retry: false, staleTime: 300_000,
    enabled: methods.some(value => value.startsWith("oidc:")),
    queryFn: async () => (await publicV1Request<{ social_auth?: SocialConfig }>("/config")).social_auth ?? {},
  });
  const accept = (result: ReauthenticationResult) => {
    setPassword(""); setCode(""); setRecovery(false);
    if (result.verified) {
      setFactor(null); setPhoneToken("");
      void client.invalidateQueries({ queryKey: reauthenticationKey });
      void client.invalidateQueries({ queryKey: deletionKey() });
      onVerified();
    } else if (result.factor_required && result.factor_token) setFactor(result);
  };
  const verify = useMutation({ mutationFn: async () => {
    const sent = submittedCode(code, usingRecovery);
    if (factor?.factor_token) return post<ReauthenticationResult>("/social/factor", { token: factor.factor_token, code: sent });
    if (method === "phone") return post<ReauthenticationResult>("/phone/confirm", { token: phoneToken, code });
    return post<ReauthenticationResult>("", { password, code: sent });
  }, onSuccess: accept });
  const phone = useMutation({ mutationFn: () => post<{ token: string }>("/phone/start"), onSuccess: result => { setPhoneToken(result.token); setCode(""); verify.reset(); } });
  const social = useMutation({ mutationFn: reauthenticateMemberSocial, onSuccess: accept });
  const pending = verify.isPending || phone.isPending || social.isPending;
  const socialMethod = !["password", "totp", "phone"].includes(method);
  const providerName = socialMethod ? signInProviderName(method, config.data) : "";
  const passwordNeeded = !factor && (method === "password" || (method === "totp" && methods.includes("password")));
  // Only where the authenticator answers may a recovery code stand in (decision 2097), and only
  // behind a first factor already proved: the password, or the provider in the factor step. A
  // passwordless account's step-up is TOTP-only (line-web-03-r3 F5).
  const recoveryAllowed = factor ? factor.factor_required === "totp"
    : methods.includes("password") && methods.includes("totp") && (method === "totp" || method === "password");
  const usingRecovery = recovery && recoveryAllowed;
  const error = verify.error || phone.error || social.error;
  const fields = placeFieldErrors(error, [...(passwordNeeded ? ["password"] : []), ...(method === "password" || method === "totp" || phoneToken || factor ? ["code"] : [])]);
  const submit = () => { if (!pending && (method !== "phone" || phoneToken || factor)) verify.mutate(); };
  const retry = () => {
    if (pending) return;
    if (verify.error) submit();
    else if (phone.error) phone.mutate();
    else if (social.error) social.mutate(method);
  };
  if (!methods.length) return <p>{t`There is no available sign-in method to confirm deletion. Contact your makerspace for help.`}</p>;
  return <div className="grid gap-3">
    <p className="text-sm text-muted">{t`Confirm your identity with a fresh sign-in. Verification lasts ten minutes.`}</p>
    <Field label={t`Verification method`}><select className="desk-input" value={method} disabled={pending} onChange={event => {
      setMethod(event.target.value); setPassword(""); setCode(""); setRecovery(false); setFactor(null); setPhoneToken("");
      verify.reset(); phone.reset(); social.reset();
    }}>{methods.map(value => <option key={value} value={value}>{value === "totp" ? t`Authenticator` : value === "phone" ? t`Phone code` : value === "password" ? t`Password` : signInProviderName(value, config.data)}</option>)}</select></Field>
    {socialMethod && !factor ? <button type="button" className="desk-button" disabled={pending} onClick={() => social.mutate(method)}>{t`Confirm with ${providerName}`}</button> : null}
    {method === "phone" && !factor ? <button type="button" className="desk-button" disabled={pending} onClick={() => phone.mutate()}>{phoneToken ? t`Send a new phone verification code` : t`Send phone verification code`}</button> : null}
    {factor ? <LiveStatus>{factor.factor_required === "totp" ? t`Enter your authenticator code.` : factor.factor_required === "phone" ? t`Enter the verification code sent to your phone.` : t`Enter the verification code sent to your email.`}</LiveStatus> : null}
    {factor ? <button type="button" className="desk-button" disabled={pending} onClick={() => { setFactor(null); setCode(""); setRecovery(false); verify.reset(); social.reset(); }}>{t`Restart provider verification`}</button> : null}
    {!socialMethod || factor ? <form className="grid gap-3" onSubmit={event => { event.preventDefault(); submit(); }}>
      {passwordNeeded ? <Field label={t`Current password`} error={fields.on("password")}><input className="desk-input" type="password" autoComplete="current-password" required value={password} onChange={event => setPassword(event.target.value)} /></Field> : null}
      {method === "password" || method === "totp" || phoneToken || factor ? <Field label={usingRecovery ? t`Recovery code` : method === "password" ? t`Authenticator code (if enabled)` : t`Verification code`} error={fields.on("code")}><input className="desk-input" {...codeInputProps(usingRecovery)} pattern={usingRecovery ? undefined : "[0-9]{6}"} required={method !== "password"} value={code} onChange={event => setCode(event.target.value)} /></Field> : null}
      {recoveryAllowed && (method === "password" || method === "totp" || factor) ? <RecoveryCodeSwitch recovery={usingRecovery} disabled={pending} onChange={next => { setRecovery(next); setCode(""); verify.reset(); }} /> : null}
      <button className="desk-button-primary" disabled={pending || (method === "phone" && !phoneToken)}>{pending ? <><BoxArt size={16} mono />{t`Verifying…`}</> : t`Verify identity for deletion`}</button>
    </form> : null}
    {fields.general ? <ErrorText message={fields.general} onRetry={isRetryable(error) ? retry : undefined} /> : null}
  </div>;
}

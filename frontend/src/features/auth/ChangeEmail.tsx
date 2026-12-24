import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { LogoLoader } from "../../components/LogoLoader";
import { ErrorText, Field } from "../../components/ui";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { OldAddressWarning } from "./OldAddressWarning";
import { accountEmail, accountEmailKey, requestEmailChange } from "./emailChangeApi";

/**
 * The person's own address and the form to change it (decision 2263d). The answer is the same for an
 * address that is already used, so this screen never says that one is.
 */
export function ChangeEmail() {
  const [email, setEmail] = useState("");
  const [sentTo, setSentTo] = useState("");
  const profile = useQuery({ queryKey: accountEmailKey, queryFn: accountEmail, retry: false });
  const change = useMutation({ mutationFn: (address: string) => requestEmailChange(address),
    onSuccess: (_answer, address) => { setSentTo(address); setEmail(""); } });
  const address = email.trim();
  const errors = placeFieldErrors(change.error, ["email"]);
  if (profile.isLoading) return <LogoLoader label={t`Loading your e-mail address…`} size={48} className="min-h-16 py-3" />;
  if (profile.error) return <ErrorText message={authErrorMessage(profile.error, t`Couldn't load your e-mail address. Try again.`)}
    onRetry={isRetryable(profile.error) ? () => void profile.refetch() : undefined} />;
  const current = profile.data?.email;
  return <form className="grid gap-4" noValidate onSubmit={event => { event.preventDefault(); if (address && !change.isPending) { setSentTo(""); change.mutate(address); } }}>
    <p className="break-words text-sm text-ink">{current ? t`Your address is ${ph({ email: current })}.` : t`Your account has no e-mail address yet.`}</p>
    <Field label={t`New e-mail address`} error={errors.on("email") ?? ""}
      hint={t`We send a link to the new address. Your address changes only when you open that link, and then you sign in again.`}>
      <input className="desk-input w-full" type="email" autoComplete="email" maxLength={254} value={email} disabled={change.isPending}
        onChange={event => { setEmail(event.target.value); if (change.error) change.reset(); }} />
    </Field>
    <p className="text-sm text-muted">{t`Open invitations and ticket links sent to your old address stop working for this account. Use them first, or ask for new ones after the change.`}</p>
    <OldAddressWarning profile={profile.data} />
    {errors.general ? <ErrorText message={authErrorMessage(change.error, errors.general)} /> : null}
    <button type="submit" className="desk-button min-h-11 justify-self-start" disabled={!address || change.isPending}>
      {change.isPending ? t`Sending…` : t`Send the link`}</button>
    {sentTo ? <LiveStatus className="break-words text-sm text-success-ink">{t`We sent an e-mail to ${ph({ email: sentTo })}. Open the link in it in this browser within one hour.`}</LiveStatus> : null}
  </form>;
}

import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useMutation } from "@tanstack/react-query";
import { CenteredCardLayout } from "../../components/layouts";
import { Field } from "../../components/ui/Field";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { isRetryable } from "../../lib/api/errors";
import { ErrorText } from "../../components/ui";
import { useSignInConfigQuery } from "./usePublicSignInConfig";
import { completeSocialRestore, startSocialRestore } from "./phoneAuthApi";
import type { SocialConfig } from "./socialSdk";
import { requireUrl, safeExternalUrl } from "../../lib/urlSafety";
import { LiveStatus } from "../../components/ui/LiveStatus";

const NONCE_KEY = "spaceworks.restore.social.nonce";

/** What the provider sent back to `/account/restore`: a `code` (OIDC) or an `id_token` (Google, Apple), plus our `state`. */
export type SocialRestoreReturn = { state: string; code: string; idToken: string };

/** Reads the provider's return from the query string or fragment; an empty `state` means this is not a return. */
export function readSocialRestoreReturn(search: string, hash: string): SocialRestoreReturn {
  const query = new URLSearchParams(search);
  const fragment = new URLSearchParams(hash.replace(/^#/, ""));
  const pick = (key: string) => query.get(key) || fragment.get(key) || "";
  // The emailed restore link also carries a fragment; it has `email`, never a provider state.
  return { state: fragment.get("email") ? "" : pick("state"), code: pick("code"), idToken: pick("id_token") };
}

function storedNonce() { try { return sessionStorage.getItem(NONCE_KEY) ?? ""; } catch { return ""; } }

export function providerOptions(config: SocialConfig | undefined) {
  const out: { value: string; label: string }[] = [];
  if (config?.google?.enabled) out.push({ value: "google", label: t`Google` });
  if (config?.apple?.enabled) out.push({ value: "apple", label: t`Apple` });
  for (const [key, row] of Object.entries(config ?? {})) {
    if (key.startsWith("oidc:") && row && typeof row === "object" && row.enabled) out.push({ value: key, label: ("display_name" in row && row.display_name) || key.slice(5) });
  }
  return out;
}

/**
 * Restore an archived account that has no email or phone, using the provider it signed in with.
 * Step one posts the username and provider and sends the browser to the provider (a fresh sign-in
 * is mandatory); the provider returns here and step two redeems the proof. GitHub cannot prove
 * fresh authentication, so it is never offered.
 */
export function AccountRestoreSocial({ footer, returned }: { footer: ReactNode; returned: SocialRestoreReturn }) {
  const [username, setUsername] = useState("");
  const [provider, setProvider] = useState("");
  const config = useSignInConfigQuery();
  const options = providerOptions(config.data?.social_auth);
  const chosen = provider || options[0]?.value || "";
  const start = useMutation({
    mutationFn: () => startSocialRestore(username.trim(), chosen, `${window.location.origin}/account/restore`),
    onSuccess: result => {
      try { sessionStorage.setItem(NONCE_KEY, result.nonce); } catch { /* a blocked store only costs the return step */ }
      window.location.assign(requireUrl(safeExternalUrl(result.authorization_url), t`The sign-in address is invalid.`));
    },
  });
  const complete = useMutation({
    mutationFn: () => completeSocialRestore({ state: returned.state, nonce: storedNonce(), ...(returned.code ? { code: returned.code } : { id_token: returned.idToken }) }),
    onSettled: () => { try { sessionStorage.removeItem(NONCE_KEY); } catch { /* ignore */ } },
  });
  const fired = useRef(false);
  // A failed return must not be a dead end: "Start again" drops it and shows the form.
  const [dropped, setDropped] = useState(false);
  const isReturn = !dropped && Boolean(returned.state && (returned.code || returned.idToken));
  const { mutate: finish } = complete;
  useEffect(() => {
    if (!isReturn || fired.current) return;
    fired.current = true;
    finish();
  }, [isReturn, finish]);
  const failure = start.error ?? complete.error;
  const configFailure = !isReturn ? config.error : null;
  const done = complete.isSuccess;
  const canStart = username.trim().length > 0 && Boolean(chosen) && !start.isPending;
  return <CenteredCardLayout state={!isReturn && config.isLoading ? { status: "loading" } : { status: "ready" }} title={t`Restore your account`} media={{ icon: "User", tone: "accent" }}
    body={done ? <LiveStatus>{complete.data.detail}</LiveStatus>
      : isReturn ? t`Checking your sign-in with the provider…`
      : t`For an archived account with no email or phone. Enter your username and sign in again with the provider you used. Previous memberships, sessions and device access remain revoked.`}
    primary={done ? { label: t`Return to sign-in`, href: "/member" }
      : isReturn && complete.isError ? { label: t`Start again`, onClick: () => { complete.reset(); setDropped(true); } } : {
      label: t`Continue to provider`, pending: start.isPending || complete.isPending, pendingLabel: t`Please wait…`,
      disabled: !canStart || isReturn,
      disabledReason: options.length ? t`Enter your username.` : t`No provider can restore an account on this deployment.`,
      onClick: () => (document.getElementById("account-restore-social-form") as HTMLFormElement)?.requestSubmit(),
    }}
    escape={done ? undefined : { label: t`Return to sign-in`, href: "/member" }}
    footer={done ? undefined : footer}
    content={!done && !isReturn ? <form id="account-restore-social-form" className="grid gap-4" onSubmit={event => { event.preventDefault(); if (canStart) start.mutate(); }}>
      <Field label={t`Username`}><input className="desk-input w-full" autoComplete="username" maxLength={150} value={username} onChange={event => setUsername(event.target.value)} required /></Field>
      {options.length ? <Field label={t`Provider`}>
        <select className="desk-input w-full" value={chosen} onChange={event => setProvider(event.target.value)}>
          {options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select>
      </Field> : configFailure ? <ErrorText message={authErrorMessage(configFailure)}
        onRetry={isRetryable(configFailure) ? () => void config.refetch() : undefined} />
        : null}
      {failure ? <p role="alert" className="text-sm text-danger">{authErrorMessage(failure, t`Unable to continue.`)}</p> : null}
      <button type="submit" hidden aria-hidden="true" tabIndex={-1} />
    </form> : failure ? <p role="alert" className="text-sm text-danger">{authErrorMessage(failure, t`That sign-in could not restore the account.`)}</p> : undefined} />;
}

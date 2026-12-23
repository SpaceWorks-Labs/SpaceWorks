import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";

import { ErrorText } from "../../components/ui";
import { useSignInConfigQuery } from "./usePublicSignInConfig";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import type { SocialIdentity } from "./LinkedSignInList";
import {
  beginRedirectLink, completeRedirectLink, linkableProviders, linkApple, mountGoogleLink,
  type LinkableProvider, type RedirectProvider,
} from "./socialLink";
import { BoxArt } from "../../components/BoxSpinner";
import { HostedLinkButtons } from "./HostedIdpButtons";
import { hostedProviders } from "./hostedIdp";
import { useNavigationPending } from "./useNavigationPending";

type IdTokenChoice = Extract<LinkableProvider, { clientId: string }>;

/**
 * "Link another way to sign in": offered only for providers this deployment has configured for the
 * browser (public `/config`), and only those not linked yet. Nothing renders when none qualify.
 * GitHub and OIDC leave for the provider and return here, where the link is finished on mount.
 */
export function LinkSignInProviders({ linked, onLinked }: { linked: readonly string[]; onLinked: (row: SocialIdentity) => void }) {
  const config = useSignInConfigQuery().data?.social_auth;
  const [error, setError] = useState<unknown>();
  const returned = useRef(onLinked); returned.current = onLinked;
  useEffect(() => {
    completeRedirectLink().then(row => { if (row) returned.current(row); }, reason => setError(reason));
  }, []);
  const choices = linkableProviders(config, linked);
  const hosted = hostedProviders(config).filter(provider => !linked.includes(provider.key));
  const message = error ? <ErrorText message={authErrorMessage(error, t`Couldn't link that account. Try again.`)} /> : null;
  if (!choices.length && !hosted.length) return message;
  const fail = (reason: unknown) => setError(reason);
  const done = (row: SocialIdentity) => { setError(undefined); onLinked(row); };
  return <section className="grid gap-3" aria-label={t`Link another sign-in`}>
    <h3 className="font-semibold text-ink">{t`Link another way to sign in`}</h3>
    <div className="flex flex-wrap items-start gap-3">
      {choices.map(choice => !("clientId" in choice)
        ? <RedirectLink key={choice.provider} provider={choice.provider} label={choice.label} onError={fail} />
        : choice.provider === "google"
          ? <GoogleLink key="google" choice={choice} onLinked={done} onError={fail} />
          : <AppleLink key="apple" choice={choice} onLinked={done} onError={fail} />)}
      {hosted.length ? <HostedLinkButtons providers={hosted} config={config} onLinked={done} onError={fail} /> : null}
    </div>
    {message}
  </section>;
}

function RedirectLink({ provider, label, onError }: { provider: RedirectProvider; label: string; onError: (error: unknown) => void }) {
  const [pending, setPending] = useNavigationPending();
  return <button type="button" className="desk-button min-h-11" disabled={Boolean(pending)} onClick={() => {
    setPending(provider);
    beginRedirectLink(provider).catch(error => { setPending(""); onError(error); });
  }}>{pending ? t`Opening ${label}…` : t`Link ${label}`}</button>;
}

function GoogleLink({ choice, onLinked, onError }: { choice: IdTokenChoice; onLinked: (row: SocialIdentity) => void; onError: (error: unknown) => void }) {
  const [open, setOpen] = useState(false);
  const host = useRef<HTMLDivElement>(null);
  const done = useRef(onLinked); done.current = onLinked;
  const failed = useRef(onError); failed.current = onError;
  useEffect(() => {
    if (!open || !host.current) return;
    // Each opening asks for a fresh one-time nonce; the provider button links on press.
    const failure = (error: unknown) => { setOpen(false); failed.current(error); };
    mountGoogleLink(host.current, choice.clientId, row => done.current(row), failure).catch(failure);
  }, [open, choice.clientId]);
  return open ? <div ref={host} role="group" aria-label={t`Google account chooser`} />
    : <button type="button" className="desk-button min-h-11" onClick={() => setOpen(true)}>{t`Link Google`}</button>;
}

function AppleLink({ choice, onLinked, onError }: { choice: IdTokenChoice; onLinked: (row: SocialIdentity) => void; onError: (error: unknown) => void }) {
  const [pending, setPending] = useState(false);
  return <button type="button" className="desk-button min-h-11" disabled={pending} onClick={() => {
    setPending(true);
    linkApple(choice.clientId).then(onLinked, onError).finally(() => setPending(false));
  }}>{pending ? <><BoxArt size={16} mono />{t`Linking Apple…`}</> : t`Link Apple`}</button>;
}

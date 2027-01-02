import { t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { lazy, Suspense, useState } from "react";
import { captchaChallenge } from "../../lib/api/authErrorCopy";
import { LogoLoader } from "../LogoLoader";

const TurnstileWidget = lazy(() => import("./TurnstileWidget").then(m => ({ default: m.TurnstileWidget })));

export const TURNSTILE_TOKEN_HEADER = "X-Turnstile-Token";

/**
 * The CAPTCHA step of a sign-in form. `configuredKey` is `/api/v1/config`'s `turnstile_site_key`
 * (absent until the deployment has keys); without it the widget's code is never even imported.
 * `catchError` returns true when the refusal asked for a check, and `slot` then renders it;
 * a page the deployment did not list for the check links to one that has it (aud-security r3 R3);
 * the token arrives in `onToken`, which resubmits with `tokenHeaders(token)`.
 */
export function useTurnstileGate(configuredKey: string | undefined, onToken: (token: string) => void) {
  const [challenge, setChallenge] = useState<{ siteKey: string; action: string; page?: string; round: number } | null>(null);
  const catchError = (error: unknown) => {
    const next = captchaChallenge(error);
    if (!next || !configuredKey) return false;
    setChallenge(current => ({ siteKey: next.siteKey || configuredKey, action: next.action, page: next.page, round: (current?.round ?? 0) + 1 }));
    return true;
  };
  if (challenge?.page) {
    const host = new URL(challenge.page).host;
    const slot = <div className="grid gap-2" role="group" aria-label={t`Confirm you're a person`}>
      <p role="status" className="text-sm font-semibold text-ink"><Trans>This page can't show the check that you're a person. Sign in at {host} instead.</Trans></p>
      <a href={challenge.page} className="desk-button min-h-11 justify-self-start">{t`Open ${host}`}</a>
    </div>;
    return { catchError, slot, reset: () => setChallenge(null) };
  }
  const slot = challenge ? <Suspense fallback={<LogoLoader label={t`Loading the check…`} size={48} className="min-h-16 py-3" />}>
    <TurnstileWidget key={challenge.round} siteKey={challenge.siteKey} action={challenge.action}
      onToken={onToken} onExpired={() => setChallenge(current => current && { ...current, round: current.round + 1 })} />
  </Suspense> : null;
  return { catchError, slot, reset: () => setChallenge(null) };
}

export function tokenHeaders(token?: string): Record<string, string> {
  return token ? { [TURNSTILE_TOKEN_HEADER]: token } : {};
}

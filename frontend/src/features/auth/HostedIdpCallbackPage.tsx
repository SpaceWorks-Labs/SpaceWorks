import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";

import { CenteredCardLayout } from "../../components/layouts";
import { setAccessToken } from "../../lib/api";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { markUsernameReview } from "../profile/username/usernameApi";
import { MfaFlow } from "./MfaFlow";
import { isMfaChallenge, type MfaChallenge } from "./mfaApi";
import { exchangeHostedToken, linkHostedToken, takePending, takeSupabaseFragment } from "./hostedIdp";

type Outcome = { status: "working" } | { status: "failed"; message: string; returnTo: string }
  | { status: "mfa"; challenge: MfaChallenge; returnTo: string };

// Read once per page load (React's strict mode mounts twice): the token never outlives this module
// variable, never reaches storage, and the fragment is gone from the address bar on first read.
let started: Promise<Outcome> | null = null;

async function finish(): Promise<Outcome> {
  const { token, error } = takeSupabaseFragment();
  const pending = takePending("supabase");
  const returnTo = pending?.returnTo ?? "/";
  if (!pending || !token || error) {
    return { status: "failed", returnTo, message: pending
      ? t`Supabase sign-in was cancelled or refused. Try again.`
      : t`This sign-in link has expired or was opened in another tab. Start again from the sign-in page.` };
  }
  try {
    if (pending.intent === "link") {
      await linkHostedToken(pending.slug, token, pending.nonce);
    } else {
      const result = await exchangeHostedToken(pending.slug, token, pending.nonce);
      if (isMfaChallenge(result)) return { status: "mfa", challenge: result, returnTo };
      setAccessToken(result.access, "person");
      if (result.outcome === "created") markUsernameReview();
    }
  } catch (failure) {
    return { status: "failed", returnTo, message: authErrorMessage(failure, "We couldn't sign you in with that account. Try again.") };
  }
  window.location.replace(returnTo);
  return { status: "working" };
}

/**
 * `/auth/supabase/callback`: where Supabase Auth returns the browser (decision 949). It finishes the
 * sign-in or link this tab started and goes back to the page the person came from.
 */
export function HostedIdpCallbackPage() {
  const [outcome, setOutcome] = useState<Outcome>({ status: "working" });
  useEffect(() => {
    started ??= finish();
    void started.then(setOutcome);
  }, []);
  if (outcome.status === "mfa") {
    return <MfaFlow challenge={outcome.challenge} onCancel={() => window.location.replace(outcome.returnTo)}
      onComplete={(result) => { setAccessToken(result.access, "person"); window.location.replace(outcome.returnTo); }} />;
  }
  if (outcome.status === "failed") {
    return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "ShieldAlert", tone: "warn" }}
      title={t`Sign-in didn't finish`} body={<p role="alert">{outcome.message}</p>}
      primary={{ label: t`Back to sign in`, href: outcome.returnTo }} />;
  }
  return <CenteredCardLayout state={{ status: "loading" }} title={t`Signing you in…`}
    body={<p role="status">{t`Finishing sign-in with Supabase…`}</p>}
    primary={{ label: t`Signing you in…`, pending: true, pendingLabel: t`Signing you in…`, onClick: () => undefined }} />;
}

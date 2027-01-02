import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";

import { CenteredCardLayout } from "../../components/layouts";
import { setAccessToken } from "../../lib/api";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { markUsernameReview } from "../profile/username/usernameApi";
import { MfaFlow } from "./MfaFlow";
import { isMfaChallenge, type MfaChallenge } from "./mfaApi";
import { exchangeHostedToken, isLinkingHosted, linkHostedToken, takePending, takeSupabaseFragment } from "./hostedIdp";

type Outcome = { status: "working" } | { status: "failed"; message: string; returnTo: string; linking: boolean }
  | { status: "mfa"; challenge: MfaChallenge; returnTo: string };

async function finish(): Promise<Outcome> {
  const { token, error } = takeSupabaseFragment();
  const pending = takePending("supabase");
  const returnTo = pending?.returnTo ?? "/";
  const linking = pending?.intent === "link";
  if (!pending || !token || error) {
    return { status: "failed", returnTo, linking, message: linking
      ? t`Linking was cancelled or refused. Nothing changed on your account.`
      : pending ? t`Supabase sign-in was cancelled or refused. Try again.`
      : t`This sign-in link has expired or was opened in another tab. Start again from the sign-in page.` };
  }
  try {
    if (linking) {
      await linkHostedToken(pending.slug, token, pending.nonce);
    } else {
      const result = await exchangeHostedToken(pending.slug, token, pending.nonce);
      if (isMfaChallenge(result)) return { status: "mfa", challenge: result, returnTo };
      setAccessToken(result.access, "person");
      if (result.outcome === "created") markUsernameReview();
    }
  } catch (failure) {
    return { status: "failed", returnTo, linking, message: authErrorMessage(failure, linking
      ? t`We couldn't link that account. Try again.` : t`We couldn't sign you in with that account. Try again.`) };
  }
  window.location.replace(returnTo);
  return { status: "working" };
}

/**
 * `/auth/supabase/callback`: where Supabase Auth returns the browser (decision 949). It finishes the
 * sign-in or link this tab started and goes back to the page the person came from.
 */
export function HostedIdpCallbackPage() {
  const started = useRef<Promise<Outcome> | null>(null);
  const [linking] = useState(() => isLinkingHosted("supabase")); // read before finish() takes the attempt
  const [outcome, setOutcome] = useState<Outcome>({ status: "working" });
  useEffect(() => {
    // Both StrictMode effects must share the same fragment consumption.
    started.current ??= finish();
    let active = true;
    void started.current.then(result => { if (active) setOutcome(result); });
    return () => { active = false; };
  }, []);
  if (outcome.status === "mfa") {
    return <MfaFlow challenge={outcome.challenge} onCancel={() => window.location.replace(outcome.returnTo)}
      onComplete={(result) => { setAccessToken(result.access, "person"); window.location.replace(outcome.returnTo); }} />;
  }
  if (outcome.status === "failed") {
    return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "ShieldAlert", tone: "warn" }}
      title={outcome.linking ? t`Couldn't link that account` : t`Sign-in didn't finish`} body={<p role="alert">{outcome.message}</p>}
      primary={{ label: outcome.linking ? t`Back to your account` : t`Back to sign in`, href: outcome.returnTo }} />;
  }
  const working = linking ? t`Linking your account…` : t`Signing you in…`;
  return <CenteredCardLayout state={{ status: "loading" }} title={working}
    body={<p role="status">{linking ? t`Finishing the link with Supabase…` : t`Finishing sign-in with Supabase…`}</p>}
    primary={{ label: working, pending: true, pendingLabel: working, onClick: () => undefined }} />;
}

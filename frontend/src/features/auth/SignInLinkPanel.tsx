import { t } from "@lingui/core/macro";
import { useState } from "react";
import { CenteredCardLayout } from "../../components/layouts";
import { setAccessToken } from "../../lib/api";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { isMfaChallenge, type MfaChallenge, type MfaCompleted } from "./mfaApi";
import { MfaFlow } from "./MfaFlow";
import { signInWithLink } from "./notMeApi";

/**
 * The one-time sign-in link: e-mailed after "This wasn't me" where password sign-in is off, or printed on the
 * server for a superadmin who lost every second factor. The server says which session it started.
 * Nothing is sent until the button is pressed, so a mail scanner cannot spend the link.
 */
export function SignInLinkPanel({ token }: { token: string }) {
  const [pending, setPending] = useState(false);
  const [challenge, setChallenge] = useState<MfaChallenge>();
  const [error, setError] = useState("");
  const enter = ({ access, surface }: MfaCompleted) => {
    // A link made on the server starts a platform session; no password sign-in answers with that surface.
    const platform = (surface as string) === "platform";
    setAccessToken(access, platform ? "platform" : "person");
    // Two fixed paths of this app, written out so each destination is visibly a literal.
    if (platform) window.location.replace("/mfa?context=platform");
    else window.location.replace("/");
  };
  const send = async () => {
    setPending(true); setError("");
    try {
      const result = await signInWithLink(token);
      if (isMfaChallenge(result)) setChallenge(result); else enter(result);
    } catch (failure) { setPending(false); setError(authErrorMessage(failure, t`We couldn't sign you in just now. Try again.`)); }
  };
  if (challenge) return <MfaFlow challenge={challenge} onComplete={enter} onCancel={() => window.location.replace("/")} />;
  return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "ShieldCheck", tone: "accent" }}
    title={t({ id: "auth.notMe.linkTitle", message: "Sign in with your one-time link" })}
    body={t({ id: "auth.notMe.linkBodyAny", message: "This link works once. After signing in, set up again the sign-in methods you lost." })}
    content={error ? <p role="alert" className="text-sm text-danger">{error}</p> : undefined}
    primary={{ label: t`Sign in`, pending, pendingLabel: t`Signing in…`, onClick: () => void send() }} />;
}

import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CenteredCardLayout } from "../../components/layouts";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { clearAccessToken, refreshAccessToken } from "../../lib/api";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { accountEmail, accountEmailKey, confirmEmailChange } from "./emailChangeApi";
import { OldAddressWarning } from "./OldAddressWarning";
import { useNoReferrer } from "./useNoReferrer";

// Read once from `#token=` and dropped from the address bar; it survives React's double state initialiser.
let held = "";
function takeToken() {
  if (window.location.hash) {
    held = new URLSearchParams(window.location.hash.replace(/^#/, "")).get("token") ?? "";
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
  }
  return held;
}

/**
 * The link sent to a new e-mail address (`/security/email#token=...`, decision 2263d). It works for the
 * signed-in person who asked, and only when they press the button: opening a mail changes nothing.
 */
export function ConfirmEmailPage() {
  useNoReferrer();
  const [token] = useState(takeToken);
  const [signedIn, setSignedIn] = useState<boolean>();
  useEffect(() => {
    let active = true;
    refreshAccessToken("person").then(ok => { if (active) setSignedIn(Boolean(ok)); }, () => { if (active) setSignedIn(false); });
    return () => { active = false; };
  }, []);
  const confirm = useMutation({ mutationFn: () => confirmEmailChange(token), onSuccess: () => { held = ""; clearAccessToken(); } });
  const profile = useQuery({ queryKey: accountEmailKey, queryFn: accountEmail, retry: false, enabled: signedIn === true && !confirm.data });
  const signIn = { label: t`Sign in`, href: "/member" };
  const title = t`Confirm your new e-mail address`;
  if (!token) return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Mail", tone: "warn" }} title={t`This link is incomplete`}
    body={t`Open the link from the e-mail again, or ask for a new one on your account security page.`}
    primary={{ label: t`Account security`, href: "/mfa" }} />;
  if (confirm.data) return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Check", tone: "success" }} title={t`Your e-mail address is changed`}
    body={<LiveStatus as="div" className="grid gap-3 break-words"><p>{t`Your account now uses ${ph({ email: confirm.data.email })}.`}</p>
      <p>{t`We signed you out everywhere. Sign in again with the new address.`}</p></LiveStatus>} primary={signIn} />;
  if (signedIn === undefined) return <CenteredCardLayout title={title} state={{ status: "loading" }} body={null} primary={signIn} />;
  if (!signedIn) return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Mail", tone: "accent" }} title={title}
    body={t`Sign in to the account that asked for this change, in this browser. Then open the link in the e-mail again.`} primary={signIn} />;
  return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Mail", tone: "accent" }} title={title}
    body={<div className="grid gap-3"><p>{t`Your account will use this address to sign in. We then sign you out everywhere and tell your old address.`}</p>
      <p>{t`Linked sign-in providers stay linked. You can remove them on your account security page.`}</p>
      {profile.isLoading ? null : <OldAddressWarning profile={profile.data} />}</div>}
    content={confirm.error ? <p role="alert" className="text-sm text-danger">{authErrorMessage(confirm.error, t`We couldn't change your address just now. Try again.`)}</p> : undefined}
    primary={{ label: t`Use this address`, pending: confirm.isPending, pendingLabel: t`Changing your address…`, onClick: () => confirm.mutate() }}
    escape={{ label: t`Keep my old address`, href: "/mfa" }} />;
}

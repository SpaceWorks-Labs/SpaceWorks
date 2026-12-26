import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { CenteredCardLayout } from "../../components/layouts";
import { authErrorMessage } from "../../lib/api/authErrorCopy";
import { PageHelp } from "../help/PageHelp";
import { previewNotMe, reportNotMe, type NotMeResult } from "./notMeApi";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { SignInLinkPanel } from "./SignInLinkPanel";
import { SendLinkAgain } from "./SendLinkAgain";
import { useNoReferrer } from "./useNoReferrer";

// The token survives a second render (React's strict mode runs state initialisers twice) but
// never the address bar: it is read from `#token=` and the fragment is dropped at once.
let heldToken = "";
let heldSignIn = "";
function takeFragment() {
  if (window.location.hash) {
    const fragment = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    heldToken = fragment.get("token") ?? "";
    heldSignIn = fragment.get("signin") ?? "";
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
  }
  return { token: heldToken, signIn: heldSignIn };
}

/** Who the MFA-reset rule lets reset two-step sign-in for this person, from the server's answer. */
function resetRule(result: NotMeResult) {
  const spaces = result.mfa_reset.space_managers_of.map(space => space.name);
  if (spaces.length) return t({ id: "auth.notMe.olderFactorsSpaces", message: `Older passkeys and authenticator apps were not changed. If you can't use them, ask the platform administrator or the Space Manager of ${ph({ spaces: spaces.join(", ") })} to reset two-step sign-in.` });
  return t({ id: "auth.notMe.olderFactors", message: "Older passkeys and authenticator apps were not changed. If you can't use them, ask the platform administrator to reset two-step sign-in." });
}

/** Older calendar links stay: they are read without signing in, so the person has to know. */
function olderCalendars(removed: NonNullable<NotMeResult["removed"]>) {
  const count = removed.older_calendar_links ?? 0;
  return count > 0 && t({ id: "auth.notMe.olderCalendars", message: `Older calendar links still work: ${ph({ count })}. If you don't know one, switch it off where you made it.` });
}

/** What the server says it removed, one plain line each. */
function removedLines(removed: NotMeResult["removed"]) {
  if (!removed) return [];
  const providers = removed.providers.join(", ");
  return [
    removed.phone && t({ id: "auth.notMe.removedPhone", message: "We unlinked your phone number." }),
    providers && t({ id: "auth.notMe.removedProviders", message: `We unlinked these sign-in providers: ${ph({ providers })}.` }),
    removed.authenticator && t({ id: "auth.notMe.removedAuthenticator", message: "We removed a newly added authenticator app." }),
    removed.passkeys > 0 && t({ id: "auth.notMe.removedPasskeys", message: `We removed newly added passkeys: ${ph({ count: removed.passkeys })}.` }),
    removed.recovery_codes && t({ id: "auth.notMe.removedRecoveryCodes", message: "We removed your recovery codes." }),
    (removed.calendar_links ?? 0) > 0 && t({ id: "auth.notMe.removedCalendarLinks", message: `We switched off newly made calendar links: ${ph({ count: removed.calendar_links ?? 0 })}.` }),
    (removed.browser_alerts ?? 0) > 0 && t({ id: "auth.notMe.removedBrowserAlerts", message: "We switched off browser notifications. Turn them on again in the browsers you use." }),
    (removed.staff_invitations ?? 0) > 0 && t({ id: "auth.notMe.removedInvitations", message: `We ended open staff invitations sent from your account: ${ph({ count: removed.staff_invitations ?? 0 })}. Send the ones you meant again.` }),
    (removed.staff_roles ?? 0) > 0 && t({ id: "auth.notMe.removedStaffRoles", message: `We took back staff roles given by invitations sent from your account: ${ph({ count: removed.staff_roles ?? 0 })}.` }),
    olderCalendars(removed),
  ].filter((line): line is string => Boolean(line));
}

/** The same list before anything happens. */
function plannedLines(removed: NonNullable<NotMeResult["removed"]>) {
  const providers = removed.providers.join(", ");
  const lines = [
    removed.phone && t({ id: "auth.notMe.planPhone", message: "unlink your phone number;" }),
    providers && t({ id: "auth.notMe.planProviders", message: `unlink these sign-in providers: ${ph({ providers })};` }),
    removed.authenticator && t({ id: "auth.notMe.planAuthenticator", message: "remove a newly added authenticator app;" }),
    removed.passkeys > 0 && t({ id: "auth.notMe.planPasskeys", message: `remove newly added passkeys: ${ph({ count: removed.passkeys })};` }),
    removed.recovery_codes && t({ id: "auth.notMe.planRecoveryCodes", message: "remove your recovery codes;" }),
    (removed.calendar_links ?? 0) > 0 && t({ id: "auth.notMe.planCalendarLinks", message: `switch off newly made calendar links: ${ph({ count: removed.calendar_links ?? 0 })};` }),
    (removed.browser_alerts ?? 0) > 0 && t({ id: "auth.notMe.planBrowserAlerts", message: "switch off browser notifications in every browser;" }),
    (removed.staff_invitations ?? 0) > 0 && t({ id: "auth.notMe.planInvitations", message: `end open staff invitations sent from your account: ${ph({ count: removed.staff_invitations ?? 0 })};` }),
    (removed.staff_roles ?? 0) > 0 && t({ id: "auth.notMe.planStaffRoles", message: `take back staff roles given by invitations sent from your account: ${ph({ count: removed.staff_roles ?? 0 })};` }),
  ].filter((line): line is string => Boolean(line));
  return lines.length ? lines : [t({ id: "auth.notMe.planNothing", message: "keep your phone number, providers and passkeys: there is nothing to remove." })];
}

/**
 * "This wasn't me" from a security alert email (`/security/not-me#token=...`). Nothing changes on
 * load: the page only asks what would be removed, and acts when the person presses the button.
 */
export function NotMePage() {
  useNoReferrer();
  const help = <PageHelp article="member/security-alerts" topic="security alerts" className="flex justify-center" />;
  const [{ token, signIn }] = useState(takeFragment);
  const [state, setState] = useState<"ready" | "sending">("ready");
  const [result, setResult] = useState<NotMeResult>();
  const [error, setError] = useState("");
  const [planned, setPlanned] = useState<NotMeResult["removed"]>();
  const [byLink, setByLink] = useState(false);
  const [restores, setRestores] = useState<boolean | null>();
  const [resendable, setResendable] = useState(false);
  const [pending, setPending] = useState(false);
  const [mailless, setMailless] = useState(false);
  const [linked, setLinked] = useState(false);
  const asked = useRef(false);
  useEffect(() => {
    if (!token || asked.current) return;
    asked.current = true;
    // A refused or failed preview leaves the general list; the button then says why.
    previewNotMe(token).then(answer => { setPlanned(answer.removed); setByLink(answer.sign_in_link === true); setRestores(answer.email_restored); setResendable(answer.resend_link === true); setPending(answer.deletion_pending === true); setMailless(answer.password_reset_requested === false); setLinked(answer.linked_elsewhere === true); }, () => undefined);
  }, [token]);
  const send = async () => {
    setState("sending"); setError("");
    try { setResult(await reportNotMe(token)); }
    catch (failure) { setState("ready"); setError(authErrorMessage(failure, t`We couldn't secure your account just now. Try again, or reset your password.`)); }
  };
  if (signIn) return <SignInLinkPanel token={signIn} />;
  if (linked || result?.linked_elsewhere) {
    return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "ShieldAlert", tone: "warn" }}
      title={t({ id: "auth.notMe.linkedTitle", message: "This account was linked to another one" })}
      body={<LiveStatus as="p">{t({ id: "auth.notMe.linkedBody", message: "It has no sign-in of its own any more, so there is nothing to secure here. If you did not link it, tell the platform administrator now: only they can help." })}</LiveStatus>}
      primary={{ label: t`Done`, href: "/" }} footer={help} />;
  }
  if (result) {
    // No mail could go out for an account that waits for deletion: it is not safe yet, so the page must not say so.
    const stillEnding = result.deletion_pending === true && !result.password_reset_requested;
    // Nothing could be sent at all, for example to a disabled account: the reset page would send nothing either.
    const barred = !result.deletion_pending && !result.password_reset_requested && !result.sign_in_link;
    return <CenteredCardLayout state={{ status: "ready" }} media={stillEnding ? { icon: "ShieldAlert", tone: "warn" } : { icon: "ShieldCheck", tone: "success" }}
      title={stillEnding ? t({ id: "auth.notMe.stillEndingTitle", message: "Your account is still about to be deleted" }) : t`Your account is secured`}
      body={<LiveStatus as="div" className="grid gap-3"><p>{t`We signed you out on every device, forgot your remembered devices and turned off your old password.`}</p>
        {result.email_restored === true ? <p>{t`Your account uses this e-mail address again.`}</p>
          : result.email_restored === false ? <p>{stillEnding || barred ? t({ id: "auth.notMe.noAddressEnding", message: "Another account confirmed this e-mail address by now, so we couldn't bring it back. Your account has no address." }) : t({ id: "auth.notMe.noAddress", message: "Another account confirmed this e-mail address by now, so we couldn't bring it back. Your account has no address. After you sign in, set a new one on your account security page." })}</p> : null}
        <p>{result.deletion_pending ? result.password_reset_requested
          ? t({ id: "auth.notMe.restoreSent", message: "Your account was about to be deleted. We emailed you a link that restores it and lets you choose a new password. It works for 24 hours. Your memberships have to be given to you again." })
          : t({ id: "auth.notMe.restoreAdmin", message: "We couldn't email you a link that restores it. Ask the platform administrator now to give your account an e-mail address: only they can help you keep it." })
          : barred ? t({ id: "auth.notMe.noWayBack", message: "We can't email you a code or a link for this account. Ask the platform administrator to help you back in." })
          : result.email_restored === false && result.sign_in_link === "sent" ? t({ id: "auth.notMe.linkSentHere", message: "We emailed a link that signs you in once to this address. It works for 24 hours." })
          : result.email_restored === false ? t({ id: "auth.notMe.linkFailedHere", message: "We couldn't email you a sign-in link. Send it again, or ask the platform administrator to help you back in." })
          : result.sign_in_link === "sent" ? t({ id: "auth.notMe.linkSent", message: "Password sign-in is switched off here, so we emailed you a link that signs you in once. It works for 24 hours." })
          : result.sign_in_link === "failed" ? t({ id: "auth.notMe.linkFailed", message: "Password sign-in is switched off here and we couldn't email you a sign-in link. Ask the platform administrator to help you back in." })
          : t`We emailed you a code to choose a new password. Use it to sign in again.`}</p>
        {removedLines(result.removed).map(line => <p key={line}>{line}</p>)}
        {result.closing_later ? <p>{t({ id: "auth.notMe.closingLater", message: "A space could not be changed just now. Links and open invitations there no longer work. They are closed, and staff roles taken back, once the space allows it. Until then, check that space's staff list or ask the platform administrator." })}</p> : null}
        {result.check_spaces ? <p>{t({ id: "auth.notMe.checkSpaces", message: "You have a role in a space. Look through the staff invitations, API clients, devices and report schedules made there in the last days. The managers of your spaces get a notice." })}</p> : null}<p>{resetRule(result)}</p></LiveStatus>}
      content={result.sign_in_link ? <SendLinkAgain token={token} /> : undefined}
      primary={result.sign_in_link || result.deletion_pending || barred ? { label: t`Done`, href: "/" } : { label: t`Choose a new password`, href: "/reset-password" }} footer={help} />;
  }
  if (resendable) {
    return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "ShieldCheck", tone: "accent" }}
      title={t({ id: "auth.notMe.resendTitle", message: "Your account is already secured" })}
      body={t({ id: "auth.notMe.resendBody", message: "If the one-time sign-in link did not arrive or has run out, you can have it sent again." })}
      content={<SendLinkAgain token={token} />} primary={{ label: t`Done`, href: "/" }} footer={help} />;
  }
  if (!token) {
    return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "ShieldAlert", tone: "warn" }} title={t`This link is incomplete`}
      body={t`Open the link from the security email again. If it still doesn't work, reset your password to secure your account.`}
      primary={{ label: t`Reset your password`, href: "/reset-password" }} footer={help} />;
  }
  return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "ShieldAlert", tone: "warn" }} eyebrow={t`Security alert`}
    title={t`Didn't do this?`}
    body={<div className="grid gap-3"><p>{t`If you don't recognise the activity in the email, secure your account now. This will:`}</p>
      <ul className="grid list-disc gap-1 pl-5">{restores ? <li>{t`bring back this e-mail address;`}</li>
        : restores === false ? <li>{pending || (mailless && !byLink) ? t({ id: "auth.notMe.leavesNoAddressEnding", message: "remove the address the account has now. This address can't come back, because another account confirmed it by now;" }) : t({ id: "auth.notMe.leavesNoAddress", message: "remove the address the account has now. This address can't come back, because another account confirmed it by now, so your account has no address until you set a new one;" })}</li> : null}<li>{t`sign you out on every device and app;`}</li><li>{t`forget the devices we remembered for you;`}</li>
        <li>{pending && (restores === false || mailless) ? t({ id: "auth.notMe.willNotRestore", message: "turn off your current password. This account is about to be deleted and no email can go out for it, so only the platform administrator can keep it: tell them right away;" })
          : mailless && !byLink && !pending ? t({ id: "auth.notMe.willLeaveNoWay", message: "turn off your current password. We can't email you a code or a link for this account, so only the platform administrator can help you back in;" })
          : pending ? t({ id: "auth.notMe.willRestore", message: "turn off your current password and email you a link that restores this account, which is about to be deleted;" })
          : restores === false ? t({ id: "auth.notMe.willSendLinkHere", message: "turn off your current password and email a link that signs you in once to this address;" })
          : byLink ? t({ id: "auth.notMe.willSendLink", message: "turn off your current password and email you a link that signs you in once;" })
          : t`turn off your current password and email you a code to choose a new one.`}</li>
        {planned ? plannedLines(planned).map(line => <li key={line}>{line}</li>) : <>
          <li>{t({ id: "auth.notMe.willUnlink", message: "unlink your phone number and sign-in providers (you can link them again);" })}</li>
          <li>{t({ id: "auth.notMe.willRemoveNew", message: "remove passkeys, authenticator apps and recovery codes added since this activity." })}</li></>}</ul>
      <p>{t({ id: "auth.notMe.olderStay", message: "Older passkeys and authenticator apps stay as they are." })}</p>
      {planned && olderCalendars(planned) ? <p>{olderCalendars(planned)}</p> : null}</div>}
    content={error ? <p role="alert" className="text-sm text-danger">{error}</p> : undefined}
    primary={{ label: t`Secure my account`, pending: state === "sending", pendingLabel: t`Securing your account…`, onClick: () => void send() }}
    escape={{ label: t`It was me`, href: "/" }} footer={help} />;
}

import { formatLocale } from "../../lib/format";
import { t } from "@lingui/core/macro";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import type { SecurityActivityPage as ActivityPageResponse } from "../../generated/api";
import { useQuery } from "@tanstack/react-query";
import { ListLayout } from "../../components/layouts";
import { getAccessToken, memberRequest } from "../../lib/api";
import { browserSessionIdentity } from "../../lib/api/reauthentication";
import { eventErrorText } from "../staff/eventUi";
import { isRetryable } from "../../lib/api/errors";
import { InvitedStaffReview, type InvitedStaff } from "./InvitedStaffReview";

// Covers every name in SECURITY_ACTIONS (accounts/security_activity.py).
const activityLabels = () => new Map([
  ["auth.login_succeeded", t`Signed in`],
  ["auth.login_failed", t`Sign-in failed`],
  ["auth.logout", t`Signed out`],
  ["auth.password_changed", t`Password changed`],
  ["auth.password_reset_confirmed", t`Password reset confirmed`],
  ["auth.password_reset_requested", t`Password reset requested`],
  ["auth.device_login_succeeded", t`Signed in on a device`],
  ["auth.device_revoked", t`Device access revoked`],
  ["auth.session_revoked", t`Session revoked`],
  ["auth.sessions_revoked", t`Sessions revoked`],
  ["auth.refresh_rejected", t`Session refresh refused`],
  ["auth.mfa_enabled", t`Two-step verification enabled`],
  ["auth.mfa_disabled", t`Two-step verification disabled`],
  ["auth.mfa_failed", t`Two-step verification failed`],
  ["auth.mfa_verified", t`Two-step verification completed`],
  ["auth.mfa_recovery_used", t`Recovery code used`],
  ["auth.mfa_recovery_regenerated", t`Recovery codes regenerated`],
  ["auth.mfa_host_recovered", t`Two-step verification recovered`],
  ["auth.reauthenticated", t`Identity verified again`],
  ["auth.reauthentication_failed", t`Identity verification failed`],
  ["auth.social_identity_linked", t`Sign-in provider linked`],
  ["auth.social_identity_unlinked", t`Sign-in provider unlinked`],
  ["auth.phone_verified", t`Phone number verified`],
  ["auth.email_verified", t`Email address verified`],
  ["auth.social_login_succeeded", t`Signed in with a provider`],
  ["auth.social_login_failed", t`Provider sign-in failed`],
  ["auth.social_identity_link_failed", t`Could not link sign-in provider`],
  ["auth.phone_login_succeeded", t`Signed in by phone`],
  ["auth.phone_login_failed", t`Phone sign-in failed`],
  ["auth.device_login_failed", t`Device sign-in failed`],
  ["auth.device_grant_revoked", t`Device grant revoked`],
  ["auth.device_logout", t`Signed out on a device`],
  ["auth.hosted_idp_login", t`Signed in with a hosted identity provider`],
  ["auth.hosted_idp_linked", t`Hosted identity provider linked`],
  ["user.password_changed", t`Password changed`],
  ["user.password_reset_via_email", t`Password reset by email`],
  ["user.password_reset", t`Password reset`],
  ["auth.logout_all", t({ id: "account.activity.logoutAll", message: "Signed out everywhere" })],
  ["auth.not_me_used", t({ id: "account.activity.notMe", message: "Account secured from a security email" })],
  ["auth.sign_in_link_used", t({ id: "account.activity.signInLink", message: "Signed in with an emailed link" })],
  ["auth.email_change_requested", t`Asked to change the e-mail address`],
  ["auth.email_changed", t`E-mail address changed`],
  ["auth.email_change_undone", t`E-mail address change undone`],
  ["account.session_revoked", t({ id: "account.activity.sessionEnded", message: "Session ended" })],
  ["member.phone_verified", t({ id: "account.activity.phoneLinked", message: "Phone number linked" })],
  ["member.phone_unlinked", t({ id: "account.activity.phoneUnlinked", message: "Phone number unlinked" })],
  ["member.email_verified", t({ id: "account.activity.emailVerified", message: "Email address verified" })],
  ["auth.passkey_registered", t({ id: "account.activity.passkeyAdded", message: "Passkey added" })],
  ["auth.passkey_renamed", t({ id: "account.activity.passkeyRenamed", message: "Passkey renamed" })],
  ["auth.passkey_removed", t({ id: "account.activity.passkeyRemoved", message: "Passkey removed" })],
  ["auth.passkey_login_succeeded", t({ id: "account.activity.passkeyLogin", message: "Signed in with a passkey" })],
  ["auth.passkey_login_failed", t({ id: "account.activity.passkeyLoginFailed", message: "Passkey sign-in failed" })],
]);

export function SecurityActivityPage() {
  const location = useLocation();
  const [params, setParams] = useSearchParams();
  const requested = Number(params.get("page") ?? 1);
  const page = Number.isSafeInteger(requested) && requested > 0 ? requested : 1;
  const setPage = (next: number, replace = false) => setParams(current => {
    const updated = new URLSearchParams(current);
    if (next === 1) updated.delete("page"); else updated.set("page", String(next));
    return updated;
  }, { replace });
  const query = useQuery({ queryKey: ["member-security-activity", browserSessionIdentity(getAccessToken("person")), page], queryFn: () => memberRequest<ActivityPageResponse & { invited_staff?: InvitedStaff[] }>(`/member/security-activity/?page=${page}`), staleTime: 0 });
  const labels = activityLabels();
  // The screen a worried person opens: both remedies are one press away.
  return <ListLayout header={{ title: t`Security activity`, subtitle: t`Recent sign-in and security changes for your account.`,
    meta: <div className="grid gap-2"><p>{t`See something you don't recognise? Change your password and sign out everywhere.`}</p>
      <div className="flex flex-wrap gap-2"><Link className="desk-button" to={`/reset-password?return=${encodeURIComponent(location.pathname)}`}>{t`Change your password`}</Link><Link className="desk-button" to="/mfa#sessions">{t`Sign out everywhere`}</Link></div>
      <InvitedStaffReview rows={query.data?.invited_staff ?? []} onRemoved={() => { void query.refetch(); }} /></div> }} state={{ status: query.isLoading ? "loading" : query.error ? "error" : "ready", error: query.error ? eventErrorText(query.error) : undefined, onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined }} isEmpty={query.data?.count === 0} empty={{ message: t`No recent security activity.` }} body={{ kind: "rows", rows: query.data?.results.map(row => <article key={row.id} className="flex flex-wrap justify-between gap-2 rounded-2xl border border-line bg-panel p-4"><h2 className="font-semibold">{labels.get(row.action) ?? t`Account security event`}</h2><time className="text-sm text-muted" dateTime={row.created_at}>{new Date(row.created_at).toLocaleString(formatLocale())}</time></article>) }} pagination={{ page, pageSize: 24, count: query.data?.count ?? 0, onChange: next => setPage(next), query, onGone: next => setPage(next, true) }} />;
}

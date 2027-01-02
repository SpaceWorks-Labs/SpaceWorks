import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { CenteredCardLayout } from "../../components/layouts";
import { ErrorText } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { fetchMe, staffRequest, type StaffAuthUser } from "../../lib/api";
import { restoreSession } from "../auth/sessionCheck";
import { MemberAuthPanel } from "../members/MemberAuthPanel";
import { eventStaffGrantKeys, type EventStaffGrant } from "./eventStaffGrantsApi";
import { eventErrorText } from "./eventUi";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";

const INVITE_STORAGE_KEY = "spaceworks.eventStaffInvite";

export function EventStaffInvitePage() {
  const [oidcCallback] = useState(() => {
    const query = new URLSearchParams(window.location.search);
    return ["code", "state", "error"].some((key) => query.has(key));
  });
  const [token] = useState(() => {
    const fragmentToken = new URLSearchParams(window.location.hash.slice(1)).get("token");
    if (fragmentToken) return fragmentToken;
    try { return window.sessionStorage.getItem(INVITE_STORAGE_KEY) ?? ""; }
    catch { return ""; }
  });
  const [user, setUser] = useState<StaffAuthUser | null>(null);
  const [restoring, setRestoring] = useState(true);
  const [authError, setAuthError] = useState("");
  // An outage is not "signed out": the invitation stays on screen with Retry, without a sign-in form.
  const [outage, setOutage] = useState<Error | null>(null);
  const client = useQueryClient();
  const navigate = useNavigate();
  const cancel = () => {
    try { window.sessionStorage.removeItem(INVITE_STORAGE_KEY); } catch { /* Storage may be unavailable. */ }
    navigate("/", { replace: true });
  };
  const openStaff = () => navigate("/admin/assigned-events");
  const redeem = useMutation({ mutationFn: () => staffRequest<EventStaffGrant>("/admin/event-staff-invites/redeem/", {
    method: "POST", body: JSON.stringify({ token }),
  }), onSuccess: async () => {
    try { window.sessionStorage.removeItem(INVITE_STORAGE_KEY); } catch { /* Storage may be unavailable. */ }
    window.history.replaceState(window.history.state, "", window.location.pathname);
    await client.invalidateQueries({ queryKey: eventStaffGrantKeys.accessible });
  } });
  useEffect(() => {
    let active = true;
    // Keep the invitation in this tab across OIDC's full-page redirect. Only the
    // sign-in callback consumes its query parameters; strip the bearer fragment now.
    try { if (token) window.sessionStorage.setItem(INVITE_STORAGE_KEY, token); } catch { /* OIDC also requires storage. */ }
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    // Mount MemberAuthPanel even if a prior cookie could restore a session: the
    // returned OIDC code must finish before showing invitation acceptance.
    if (oidcCallback) { setRestoring(false); return; }
    if (!restoring) return;
    restoreSession().then((restored) => restored ? fetchMe() : null)
      .then((current) => { if (active) { setUser(current); setOutage(null); } })
      .catch((error: Error) => { if (active) setOutage(isRetryable(error) ? error : null); })
      .finally(() => { if (active) setRestoring(false); });
    return () => { active = false; };
  }, [oidcCallback, token, restoring]);
  const authenticated = async () => {
    try { setUser(await fetchMe()); setAuthError(""); }
    catch (error) { setAuthError(eventErrorText(error)); }
  };
  // The member sign-in screen is this page while signing in; the invitation names itself in its eyebrow.
  if (!restoring && !user && !outage && (token || oidcCallback)) return <MemberAuthPanel eyebrow={t`Event staff invitation`}
    context={<div className="grid gap-2"><p className="text-sm text-muted">{t`Sign in with the invited account to continue.`}</p>
      {authError ? <p className="text-sm text-danger" role="alert">{authError}</p> : null}</div>}
    footer={<button className="desk-button w-full" type="button" onClick={cancel}>{t`Cancel invitation`}</button>}
    onAuthenticated={() => { void authenticated(); }} />;
  const cancelAction = { label: t`Cancel invitation`, onClick: cancel, disabled: redeem.isPending, disabledReason: redeem.isPending ? t`Wait for the invitation to finish.` : undefined };
  const primary = redeem.isSuccess
    ? { label: t`Open helper workspace`, onClick: openStaff }
    : user ? { label: t`Accept staff invitation`, pending: redeem.isPending, pendingLabel: t`Accepting…`, disabled: !token,
      disabledReason: !token ? t`The invitation link is missing its token.` : undefined, onClick: () => redeem.mutate() }
    : cancelAction;
  return <CenteredCardLayout state={{ status: "ready" }} width={480} media={{ icon: "Calendar", tone: "accent" }}
    title={t`Event staff invitation`}
    body={<p>{t`Sign in with the invited account and verify its email before accepting. This invitation can be used once.`}</p>}
    content={<div className="grid gap-3 empty:hidden">
      {restoring ? <LogoLoader size={48} className="min-h-32 py-3" /> : null}
      {!token ? <p className="text-sm text-danger" role="alert">{t`The invitation link is missing its token. Open the original invitation link again.`}</p> : null}
      {user && !redeem.isSuccess ? <p className="text-sm text-ink">{t`Signed in as ${ph({ userUsername: user.username })}.`}</p> : null}
      {outage && !user && !restoring ? <ErrorText message={eventErrorText(outage)} onRetry={() => setRestoring(true)} /> : null}
      {redeem.error ? <p className="text-sm text-danger" role="alert">{eventErrorText(redeem.error)}</p> : null}
      {redeem.isSuccess ? <LiveStatus as="div" className="grid gap-3 rounded-xl border border-line bg-surface p-4 text-sm text-ink"><p>{t`Your event staff access is active. Open your helper workspace to use it.`}</p></LiveStatus> : null}
    </div>}
    primary={primary}
    escape={user && !redeem.isSuccess ? cancelAction : undefined} />;
}

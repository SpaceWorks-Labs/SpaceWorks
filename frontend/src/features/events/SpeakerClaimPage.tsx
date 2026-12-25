import { formatEventDateTime } from "./formatEventDateTime";
import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";

import { CenteredCardLayout } from "../../components/layouts";
import { ErrorBlock } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { memberRequest, StructuredApiError } from "../../lib/api";
import { restoreSession } from "../auth/sessionCheck";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { MemberAuthPanel } from "../members/MemberAuthPanel";
import { LogoLoader } from "../../components/LogoLoader";

const CLAIM_STORAGE_KEY = "spaceworks.speakerClaim";
type Claimed = { speaker_id: number; display_name: string; event: { id: number; title: string; starts_at: string; ends_at: string; timezone_name?: string } };

function claimError(error: unknown) {
  if (error instanceof StructuredApiError && error.status === 404) return t`This speaker link is no longer valid. It may have expired, been used already, or been withdrawn. Ask the organizer for a new one.`;
  if (error instanceof StructuredApiError && error.status === 403) return t`This account can't claim speaker links right now. Contact the organizer.`;
  return error instanceof Error ? error.message : t`Unable to claim this speaker link.`;
}

/**
 * `member/speaker-claim#token=…`: links the signed-in account to a speaker slot. The token rides
 * in the fragment so it never reaches a server log or a Referer header; it is read once, the
 * fragment is cleared, and only this tab's session storage keeps it across an OIDC redirect.
 */
export function SpeakerClaimPage() {
  const { slug } = useParams();
  const tenant = useTenant();
  const tenantPath = useTenantPath(tenant.mode === "single" ? tenant.slug : slug ?? "");
  const navigate = useNavigate();
  const client = useQueryClient();
  const [oidcCallback] = useState(() => ["code", "state", "error"].some((key) => new URLSearchParams(window.location.search).has(key)));
  const [token] = useState(() => {
    const fragmentToken = new URLSearchParams(window.location.hash.slice(1)).get("token");
    if (fragmentToken) return fragmentToken;
    try { return window.sessionStorage.getItem(CLAIM_STORAGE_KEY) ?? ""; } catch { return ""; }
  });
  const [account, setAccount] = useState<{ username?: string } | null>(null);
  const [restoring, setRestoring] = useState(true);
  const forget = () => { try { window.sessionStorage.removeItem(CLAIM_STORAGE_KEY); } catch { /* Storage may be unavailable. */ } };
  // A refusal means "signed out" and opens the sign-in panel; an outage must say so and offer Retry (screens-05 F31).
  const [accountError, setAccountError] = useState<unknown>(null);
  const accountFailed = (error: unknown) => setAccountError(isRetryable(error) ? error : null);
  const loadAccount = () => { setAccountError(null); return memberRequest<{ username?: string }>("/auth/me").then(setAccount).catch(accountFailed); };
  useEffect(() => {
    let active = true;
    try { if (token) window.sessionStorage.setItem(CLAIM_STORAGE_KEY, token); } catch { /* OIDC sign-in also needs storage. */ }
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
    // Let a returning OIDC sign-in finish inside the auth panel before claiming anything.
    if (oidcCallback) { setRestoring(false); return; }
    restoreSession().then((restored) => restored ? memberRequest<{ username?: string }>("/auth/me") : null)
      .then((current) => { if (active) setAccount(current); })
      .catch((error) => { if (active) setAccountError(isRetryable(error) ? error : null); })
      .finally(() => { if (active) setRestoring(false); });
    return () => { active = false; };
  }, [oidcCallback, token]);
  const claim = useMutation({
    mutationFn: () => memberRequest<Claimed>("/member/event-speaker-claims/", { method: "POST", body: JSON.stringify({ token }) }),
    onSuccess: () => { forget(); void client.invalidateQueries({ queryKey: ["member", "event-history"] }); },
    onError: (error) => { if (error instanceof StructuredApiError && error.status === 404) forget(); },
  });
  const cancel = () => { forget(); navigate(tenantPath(""), { replace: true }); };
  if (!restoring && !account && !accountError && (token || oidcCallback)) return <MemberAuthPanel eyebrow={t`Speaker invitation`}
    context={<p className="text-sm text-muted">{t`Sign in or create an account to be listed as a speaker.`}</p>}
    footer={<button className="desk-button w-full" type="button" onClick={cancel}>{t`Not now`}</button>}
    onAuthenticated={() => { void loadAccount(); }} />;
  const done = claim.data;
  return <CenteredCardLayout state={{ status: "ready" }} width={480} media={{ icon: "Calendar", tone: "accent" }}
    title={done ? t`You're listed as a speaker` : t`Speaker invitation`}
    body={done ? <p>{t`${ph({ displayName: done.display_name })} is now linked to ${ph({ title: done.event.title })}, ${ph({ when: formatEventDateTime(done.event.starts_at, done.event.timezone_name) })}. It appears in your event history.`}</p>
      : <p>{t`Claim this invitation to link your account to the event as a speaker. The link works once.`}</p>}
    content={<div className="grid gap-3 empty:hidden">
      {restoring ? <LogoLoader size={48} className="min-h-24 py-3" /> : null}
      {!token && !done ? <p className="text-sm text-danger" role="alert">{t`The speaker link is missing its token. Open the original link again.`}</p> : null}
      {account && !done ? <p className="text-sm text-ink">{account.username ? t`Signed in as ${ph({ username: account.username })}.` : t`Signed in.`}</p> : null}
      {!account && accountError ? <ErrorBlock error={accountError as Error} onRetry={() => void loadAccount()} /> : null}
      {claim.error ? <p className="text-sm text-danger" role="alert">{claimError(claim.error)}</p> : null}
    </div>}
    primary={done ? { label: t`View your event history`, href: tenantPath("member/events/history") }
      : { label: t`Claim speaker invitation`, pending: claim.isPending, pendingLabel: t`Claiming…`, disabled: !token || !account,
        disabledReason: !token ? t`The speaker link is missing its token.` : accountError ? t`Your account could not be loaded.` : !account ? t`Sign in first.` : undefined, onClick: () => claim.mutate() }}
    escape={done ? undefined : { label: t`Not now`, onClick: cancel }} />;
}

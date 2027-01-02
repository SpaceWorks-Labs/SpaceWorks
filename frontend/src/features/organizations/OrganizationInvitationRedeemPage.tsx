import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useParams } from "react-router-dom";

import { CenteredCardLayout } from "../../components/layouts";
import {
  fetchMe,
  staffRequest,
  type StaffAuthUser,
} from "../../lib/api";
import { isRetryable } from "../../lib/api/errors";
import { eligibilityMessage } from "../../lib/eligibilityCopy";
import { restoreSession } from "../auth/sessionCheck";
import { MemberAuthPanel } from "../members/MemberAuthPanel";

type RedeemResponse = import("../../generated/api").OrganizationInvitationRedeemed;

export function OrganizationInvitationRedeemPage() {
  const { token = "" } = useParams();
  const [user, setUser] = useState<StaffAuthUser | null>(null);
  const [restoring, setRestoring] = useState(true);
  // An outage is not "signed out": it keeps the invitation page with Retry instead of the sign-in panel.
  const [outage, setOutage] = useState<Error | null>(null);
  const redeem = useMutation({
    mutationFn: () => staffRequest<RedeemResponse>("/auth/organization-invitations/redeem/", {
      method: "POST",
      body: JSON.stringify({ token }),
    }),
  });

  useEffect(() => {
    if (!restoring) return;
    let active = true;
    restoreSession()
      .then((restored) => restored ? fetchMe() : null)
      .then((current) => { if (active) { setUser(current); setOutage(null); } })
      .catch((error: Error) => { if (active) setOutage(isRetryable(error) ? error : null); })
      .finally(() => { if (active) setRestoring(false); });
    return () => { active = false; };
  }, [restoring]);

  useEffect(() => {
    if (user && token && !redeem.isPending && !redeem.isSuccess && !redeem.isError) {
      redeem.mutate();
    }
  }, [user, token, redeem]);

  // UIUX-AUDIT-1.0.0 (UX-A): the shared sign-in panel, so an account with two-step sign-in, a
  // CAPTCHA, a passkey, a social or a phone login can redeem too (a bare password form could not).
  if (!restoring && !user && !outage) return <MemberAuthPanel eyebrow={t`Organization invitation`}
    context={<p className="text-sm text-muted">{t`You've been invited to join. Sign in to bind this single-use invitation to your account. This link works once.`}</p>}
    onAuthenticated={async () => { setUser(await fetchMe()); }} />;

  return <CenteredCardLayout width={480} state={restoring || redeem.isPending ? { status: "loading" }
    : outage && !user ? { status: "error", error: outage.message, onRetry: () => setRestoring(true) } : { status: "ready" }}
    media={{ banner: redeem.isSuccess ? "success" : "accent" }} eyebrow={t`Organization invitation`}
    title={redeem.isSuccess ? t`You're in` : t`Join an organization`}
    body={redeem.isSuccess ? t`Your organization access is active. Makerspace actions remain scoped to the organization's linked makerspaces.`
      : redeem.isError ? eligibilityMessage(redeem.error) ?? redeem.error.message : t`You've been invited to join. Sign in to bind this single-use invitation to your account. This link works once.`}
    primary={redeem.isSuccess ? { label: t`Open organizations`, href: "/admin/organizations" }
      : redeem.isError ? isRetryable(redeem.error) ? { label: t`Retry`, onClick: () => redeem.mutate() }
        : { label: t`Return to directory`, href: "/" } : { label: t`Joining…`, pending: true, pendingLabel: t`Joining…`, onClick: () => undefined }} />;
}

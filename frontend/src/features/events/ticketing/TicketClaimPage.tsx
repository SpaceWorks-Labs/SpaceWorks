import { Trans } from "@lingui/react/macro";
import { formatEventDateTime } from "../formatEventDateTime";
import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";

import { CenteredCardLayout } from "../../../components/layouts";
import { ErrorBlock, ErrorText } from "../../../components/ui";
import { getAccessToken, logout, refreshAccessToken, StructuredApiError } from "../../../lib/api";
import { useTenant, useTenantPath } from "../../../lib/tenant";
import { forgetOfflineMemberData } from "../../members/memberCard/offlineCard";
import { MemberAuthPanel } from "../../members/MemberAuthPanel";
import { acceptClaim, previewClaim, ticketingKeys } from "./ticketingApi";
import { isRetryable } from "../../../lib/api/errors";
import { useTransferRequirements } from "./useTransferRequirements";

const COPY = {
  claim: { title: t`Claim your ticket`, verb: t`Claim my place`, done: t`Your place is confirmed.` },
  transfer: { title: t`Accept a ticket`, verb: t`Accept the ticket`, done: t`The ticket is now yours.` },
};

function errorText(error: unknown) {
  if (!(error instanceof StructuredApiError)) return t`Something went wrong. Try again.`;
  if (error.code === "claim_invalid" && error.body.reason === "cancelled") return t`This offer was cancelled or replaced. Look for a newer email, or ask the sender.`;
  if (error.code === "claim_invalid") return t`This link is not valid any more. Ask the sender for a new one.`;
  if (error.code === "claim_email_mismatch") return t`Sign in with the verified email address this ticket was sent to.`;
  if (error.code === "already_registered") return t`You already have a place at this event.`;
  if (error.code === "host_waiver_required") return t`Accept the current host waiver.`;
  return error.detail ?? error.message;
}

/** G27/G32: an attendee claims a seat someone bought them, or accepts a transferred ticket.
 * Nobody is registered without signing in: an unauthenticated visitor gets the sign-in panel. */
export function TicketClaimPage({ kind }: { kind: "claim" | "transfer" }) {
  const { token = "", slug } = useParams();
  const tenant = useTenant();
  const [restoring, setRestoring] = useState(!getAccessToken());
  // eslint-disable-next-line react-hooks/exhaustive-deps -- restoring is read only as its mount-time value: one token restore per mount, and re-running after setRestoring(false) would refresh the token again
  useEffect(() => { if (restoring) refreshAccessToken().finally(() => setRestoring(false)); }, []);
  const preview = useQuery({ queryKey: ticketingKeys.claim(kind, token), queryFn: () => previewClaim(kind, token),
    enabled: !restoring && Boolean(token), retry: false });
  // Links mailed before 1.0.0 name no space, so the ticket itself says where it belongs (journeys-leads-2 F2).
  const makerspaceSlug = tenant.mode === "single" ? tenant.slug : slug ?? preview.data?.makerspace_slug ?? "";
  const tenantPath = useTenantPath(makerspaceSlug);
  const accept = useMutation({
    mutationFn: (body: object) => acceptClaim(kind, token, body),
    // A waiver published since the preview must be shown before it can be accepted.
    onError: (error) => { if (error instanceof StructuredApiError && error.code === "host_waiver_required") void preview.refetch(); },
  });
  const client = useQueryClient();
  // The page reloads at its own address, so the next account lands on this same ticket.
  const switchAccount = useMutation({ mutationFn: () => logout("person"),
    onSuccess: () => { forgetOfflineMemberData(); client.clear(); window.location.reload(); } });
  const requirements = useTransferRequirements(preview.data, accept.error);
  const copy = COPY[kind];
  if (preview.error instanceof StructuredApiError && preview.error.status === 401) {
    return <MemberAuthPanel makerspaceSlug={makerspaceSlug} onAuthenticated={() => { void preview.refetch(); }} />;
  }
  const data = preview.data;
  const from = data?.from_name ?? "", title = data?.event_title ?? "", when = data ? formatEventDateTime(data.starts_at, data.timezone_name) : "", type = data?.ticket_type ?? "";
  // The place may be theirs already: the answer to an earlier press can get lost on the way (screens-05-r2 F4).
  const done = accept.data ?? (data?.registration_id ? { registration_id: data.registration_id } : undefined);
  return <CenteredCardLayout width={480} eyebrow={t`Event ticket`} title={copy.title}
    state={restoring || preview.isLoading ? { status: "loading" } : { status: "ready" }}
    body={done ? copy.done : data ? (type ? <Trans>{from} has a {type} ticket for you to <strong className="text-ink">{title}</strong> on {when}.</Trans>
      : <Trans>{from} has a ticket for you to <strong className="text-ink">{title}</strong> on {when}.</Trans>)
      : t`This ticket link could not be opened.`}
    content={<div className="grid gap-3">
      {preview.error ? <ErrorText message={errorText(preview.error)} onRetry={isRetryable(preview.error) ? () => { void preview.refetch(); } : undefined} /> : null}
      {data && !data.email_matches && !done ? <ErrorText message={t`You are signed in with a different email address than the one this ticket was sent to.`} /> : null}
      {data && !data.email_matches && !done ? <button type="button" className="desk-button min-h-11" disabled={switchAccount.isPending} onClick={() => switchAccount.mutate()}>
        {switchAccount.isPending ? t`Signing out…` : t`Sign out and use another account`}</button> : null}
      <ErrorBlock error={switchAccount.error} />
      {data && !done ? requirements.fields : null}
      {accept.error ? <ErrorText message={errorText(accept.error)} /> : null}
    </div>}
    primary={done ? { label: t`View my ticket`, href: tenantPath(`member/events/${done.registration_id}/ticket`) }
      : { label: copy.verb, pending: accept.isPending, pendingLabel: t`Working…`, onClick: () => { const body = requirements.body(); if (body) accept.mutate(body); },
        disabled: !data || !data.email_matches,
        disabledReason: data && !data.email_matches ? t`Sign in with the address the ticket was sent to.` : undefined }}
    escape={makerspaceSlug ? { label: t`All events`, href: tenantPath("events") } : { label: t`Back to the start page`, href: "/" }} />;
}

import { formatDateTime } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { StructuredApiError } from "../../lib/api/errors";
import { staffRequest } from "../../lib/api";
import { BoxArt } from "../../components/BoxSpinner";
import { ConfirmDialog, ErrorBlock } from "../../components/ui";

export function MemberEventCancel({ makerspaceId, makerspaceSlug, registrationId, status, canCancel = true, cutoffAt, timeZone, onCancelled }: {
  makerspaceId: number; makerspaceSlug: string; registrationId: number; status: string;
  canCancel?: boolean; cutoffAt?: string;
  /** persona-fx-public r2 F2: the event's own zone, as "When" on the same page uses it. */
  timeZone?: string;
  /** Lets the page say the cancellation worked once this control is gone. */
  onCancelled?: () => void;
}) {
  const queryClient = useQueryClient();
  const cancel = useMutation({
    mutationFn: () => staffRequest<{ status: "cancelled" }>(
      `/member/makerspaces/${makerspaceId}/event-registrations/${registrationId}/cancel/`,
      { method: "POST", body: JSON.stringify({}) },
    ),
    onSuccess: async () => { await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["member", makerspaceSlug, "activity"] }),
      queryClient.invalidateQueries({ queryKey: ["public-events", makerspaceSlug] }),
      queryClient.invalidateQueries({ queryKey: ["member", makerspaceSlug, "partner-events"] }),
      queryClient.invalidateQueries({ queryKey: ["member", makerspaceSlug, "payments"] }),
      // The event page's place count and the ticket page change too (UIUX-AUDIT-1.0.0 UX-A).
      queryClient.invalidateQueries({ queryKey: ["public-event", makerspaceSlug] }),
      queryClient.invalidateQueries({ queryKey: ["event-ticket", makerspaceId] }),
      queryClient.invalidateQueries({ queryKey: ["member", "event-history"] }),
    ]); onCancelled?.(); },
  });
  const [confirming, setConfirming] = useState(false);
  if (!["pending_approval", "registered", "waitlisted"].includes(status)) return null;
  if (!canCancel) return <p className="mt-1 text-sm text-muted">{t`The cancellation deadline has passed. Contact staff.`}</p>;
  return <div className="mt-1">
    {cutoffAt ? <p className="text-xs text-muted"><time dateTime={cutoffAt}>{t`Cancel before ${ph({ cutoffAt: formatDateTime(cutoffAt, { dateStyle: "medium", timeStyle: "short", timeZone: timeZone || undefined }) })}.`}</time></p> : null}
    <button className="desk-button-danger" type="button" disabled={cancel.isPending || cancel.isSuccess} onClick={() => setConfirming(true)}>
      {cancel.isPending ? <><BoxArt size={16} mono />{t`Cancelling...`}</> : cancel.isSuccess ? t`Registration cancelled` : t`Cancel registration`}
    </button>
    <ErrorBlock className="mt-1" error={cancel.error}
      onRetry={cancel.error instanceof StructuredApiError && cancel.error.status === 429 ? undefined : () => setConfirming(true)} />
    {/* UIUX-AUDIT-1.0.0 (UX-A): one click used to cancel at once, paid places included. */}
    <ConfirmDialog open={confirming} tone="danger" title={t`Cancel this registration?`}
      message={status === "waitlisted" ? t`You leave the waitlist for this event. You can join it again while it stays open.`
        : t`Your place is released for someone else. If you paid, any refund follows the event's cancellation policy.`}
      confirmLabel={t`Yes, cancel it`} cancelLabel={t`Keep my place`} onCancel={() => setConfirming(false)}
      onConfirm={() => { setConfirming(false); cancel.mutate(); }} />
  </div>;
}

import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, ErrorBlock } from "../../components/ui";
import { invalidateInventoryViews } from "../staff/queryInvalidation";
import { memberRequest } from "../../lib/api";
import { LiveStatus } from "../../components/ui/LiveStatus";

export const WITHDRAWABLE = ["pending_approval", "accepted"];

/** Withdraw my own request before anything is handed over (`loans.withdrawals`). */
export function MemberRequestWithdraw({ makerspaceId, makerspaceSlug, requestId }: { makerspaceId: number; makerspaceSlug: string; requestId: number }) {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const withdraw = useMutation({
    mutationFn: () => memberRequest<{ id: number; status: string; closed_at: string | null }>(
      `/member/makerspaces/${makerspaceId}/requests/${requestId}/withdraw`, { method: "POST", body: JSON.stringify({}) }),
    onSuccess: () => {
      setConfirming(false);
      void invalidateInventoryViews(client, makerspaceId, makerspaceSlug);
    },
  });
  if (withdraw.isSuccess) return <LiveStatus className="text-sm text-muted">{t`Request withdrawn.`}</LiveStatus>;
  return <div className="grid gap-1">
    <button type="button" className="desk-button-ghost" disabled={withdraw.isPending} onClick={() => setConfirming(true)}>{t`Withdraw`}</button>
    <ConfirmDialog open={confirming} title={t`Withdraw this request?`} message={t`Staff stop preparing it and any items held for you go back on the shelf.`}
      confirmLabel={t`Withdraw request`} cancelLabel={t`Keep it`} tone="danger" pending={withdraw.isPending}
      onConfirm={() => { setConfirming(false); withdraw.mutate(); }} onCancel={() => setConfirming(false)} />
    <ErrorBlock error={withdraw.error} onRetry={() => setConfirming(true)} />
  </div>;
}

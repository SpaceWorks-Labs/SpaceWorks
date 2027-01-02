import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ErrorText, Field, Modal } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import type { HardwareRequest } from "./Queues";
import { invalidateRequestQueues } from "./QueuesInvalidation";
import { BoxArt } from "../../../components/BoxSpinner";
import { isStaleLendingConflict, lendingRefusalText } from "../lendingRefusals";
import { useUnsavedWork } from "../../../lib/unsavedWork";

/** Staff cancel a pending or accepted request; the workflow releases any reservation it held. */
export function RequestCancelDialog({ row, makerspaceId, onClose }: { row: HardwareRequest; makerspaceId: number; onClose: () => void }) {
  const client = useQueryClient();
  const [reason, setReason] = useState("");
  useUnsavedWork(reason !== "");
  const cancel = useMutation({
    mutationFn: () => staffRequest<{ id: number; status: string; closed_at: string | null }>(
      `/admin/makerspace/${makerspaceId}/requests/${row.id}/cancel`, { method: "POST", body: JSON.stringify({ reason: reason.trim() }) }),
    onSuccess: () => {
      invalidateRequestQueues(client, makerspaceId, { inventory: true, ledger: false, needsFix: false });
      void client.invalidateQueries({ queryKey: ["dashboard", makerspaceId] });
      onClose();
    },
    // UI-EDIT-A: the request already moved on (issued, or cancelled by someone else): refresh the queues behind the dialog.
    onError: error => { if (isStaleLendingConflict(error)) invalidateRequestQueues(client, makerspaceId, { inventory: true, ledger: false, needsFix: false }); },
  });
  const stale = isStaleLendingConflict(cancel.error);
  const stockDetail = cancel.error instanceof StructuredApiError && cancel.error.code === "insufficient_stock"
    ? cancel.error.detail : undefined;
  const who = row.requester_display || row.requester_username;
  return <Modal open onClose={() => { if (!cancel.isPending) onClose(); }} title={t`Cancel request #${ph({ id: row.id })}?`}>
    <form className="grid gap-4" onSubmit={event => { event.preventDefault(); cancel.mutate(); }}>
      <p className="text-sm text-muted">{row.status === "accepted" ? t`${who}'s request closes as Cancelled and the items it held go back on the shelf. This can't be undone.` : t`${who}'s request closes as Cancelled. This can't be undone.`}</p>
      <Field label={t`Reason (optional)`} hint={t`Shown in the request history.`}><textarea className="desk-input min-h-20" maxLength={500} value={reason} onChange={event => setReason(event.target.value)} /></Field>
      <ErrorText message={stockDetail || (cancel.error ? lendingRefusalText(cancel.error) : undefined)} />
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="desk-button-ghost" disabled={cancel.isPending} onClick={onClose}>{stale ? t`Close` : t`Keep request`}</button>
        <button type="submit" className="desk-button-danger" disabled={cancel.isPending || stale}>{cancel.isPending ? <><BoxArt size={16} mono />{t`Cancelling…`}</> : t`Cancel request`}</button>
      </div>
    </form>
  </Modal>;
}

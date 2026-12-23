import { t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useMutation, useQueryClient, type QueryKey } from "@tanstack/react-query";

import { ConfirmDialog } from "../../components/ui";
import { StructuredApiError } from "../../lib/api/errors";

/** Cancel with an explicit confirmation, then refetch every affected server view.
 *
 * The queue changes for everyone behind this job, so the caller lists the request
 * lists, detail/activity and machine-summary keys to invalidate; other viewers pick the
 * shortened timeline up on their normal polling cadence.
 */
export function ServiceCancelButton({ title, onCancel, invalidate, label = t`Cancel job`, staff = false }: {
  title: string;
  onCancel: () => Promise<unknown>;
  invalidate: QueryKey[];
  label?: string;
  staff?: boolean;
}) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const cancelling = useRef(false);
  const cancel = useMutation({
    mutationFn: onCancel,
    onSuccess: async () => {
      setOpen(false);
      await Promise.all(invalidate.map(queryKey => queryClient.invalidateQueries({ queryKey })));
    },
    onSettled: () => { cancelling.current = false; },
  });
  const refused = cancel.error instanceof StructuredApiError && cancel.error.status < 500;
  const confirmLabel = refused ? t`Close` : cancel.isPending ? t`Cancelling…` : cancel.error ? t`Retry` : t`Yes, cancel job`;
  // A prepaid job was charged, and its refund is a staff decision (job_refunds.py): never promise "nothing is charged".
  const message = staff
    ? t`Cancel "${title}"? Any reserved material goes back to its pool and the requester is told. If the job was already paid, the refund waits for a staff decision.`
    : t`Cancel "${title}"? Any reserved material goes back to its pool. If you have already paid, the space will review your refund. This can't be undone.`;
  return <div className="grid gap-1">
    <button className="desk-button-danger-outline" type="button" disabled={cancel.isPending || cancel.isSuccess}
      onClick={() => { cancel.reset(); setOpen(true); }}>
      {cancel.isSuccess ? t`Cancelled` : label}
    </button>
    {!open && cancel.error ? <p className="text-sm text-danger" role="alert">{cancel.error.message}</p> : null}
    <ConfirmDialog open={open} title={t`Cancel this job?`} message={message} tone="danger"
      confirmLabel={confirmLabel}
      cancelLabel={t`Keep job`} pending={cancel.isPending} error={cancel.error}
      onConfirm={() => {
        if (refused) { setOpen(false); return; }
        if (cancelling.current) return;
        cancelling.current = true;
        cancel.mutate();
      }} onCancel={() => setOpen(false)} />
  </div>;
}

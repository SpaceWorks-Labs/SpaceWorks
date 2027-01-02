import { ph, t } from "@lingui/core/macro";
import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ErrorText, Field } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { inventoryRefusalText } from "./inventoryRefusals";
import { invalidateRequestQueues } from "./QueuesInvalidation";
import { RequestFlowDialog } from "./RequestFlowDialog";
import type { FormModalProps, ReturnRequestValues } from "./QueuesModalTypes";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type Row = NonNullable<FormModalProps<ReturnRequestValues>["row"]>;
const REASONS = ["not_returned", "reported_lost", "stolen", "other"] as const;
const reasonLabel = (reason: typeof REASONS[number]) => ({
  not_returned: t`Not returned after reminders`, reported_lost: t`The borrower reported it lost`,
  stolen: t`Stolen`, other: t`Other`,
})[reason];
const outstanding = (item: Row["items"][number]) => item.issued_quantity - item.returned_quantity - item.damaged_quantity - item.missing_quantity;

/** For a tool that will not come back (decision 2129): a reason and a remark, no photo. The server
 *  closes the loan with an issue through the request workflow; a lost charge can follow. */
export function DeclareLostDialog({ row, open, makerspaceId, onClose, onDone }: {
  row: Row; open: boolean; makerspaceId: number; onClose: () => void; onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const lines = row.items.filter(item => outstanding(item) > 0);
  const [reason, setReason] = useState<typeof REASONS[number]>("not_returned");
  const [remark, setRemark] = useState("");
  useUnsavedWork(open && remark !== "");
  const [chosen, setChosen] = useState<number[]>([]);
  const [problem, setProblem] = useState("");
  const declare = useMutation({
    mutationFn: () => staffRequest(`/admin/requests/${row.id}/declare-lost`, { method: "POST",
      body: JSON.stringify({ reason, remark: remark.trim(), item_ids: chosen }) }),
    onSuccess: () => { invalidateRequestQueues(queryClient, makerspaceId, { inventory: true, ledger: true, needsFix: false }, row); onDone(); },
  });
  useEffect(() => { if (open) { setReason("not_returned"); setRemark(""); setProblem(""); setChosen(lines.map(item => item.id)); declare.reset(); } },
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reset once per opening, not on every row re-render
    [open, row.id]);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!chosen.length) return setProblem(t`Choose at least one item that is lost.`);
    if (!remark.trim()) return setProblem(t`Add a remark: what happened and who was contacted.`);
    setProblem("");
    declare.mutate();
  }
  return <RequestFlowDialog open={open} onClose={onClose} title={t`Declare lost · request #${ph({ id: row.id })}`} formId="declare-lost-form"
    pending={declare.isPending} submitLabel={t`Declare lost`} danger>
    <form id="declare-lost-form" className="grid gap-3" onSubmit={submit}>
      <p className="text-sm text-muted">{t`Use this when a tool will not come back. No photo is needed: the issue photo stays as proof it left with the borrower. The loan closes with an issue, and you can then raise a lost charge.`}</p>
      <Field label={t`Reason`}><select className="desk-input w-full" value={reason} disabled={declare.isPending} onChange={event => setReason(event.target.value as typeof reason)}>
        {REASONS.map(value => <option key={value} value={value}>{reasonLabel(value)}</option>)}
      </select></Field>
      <fieldset className="grid gap-2"><legend className="text-sm font-medium text-ink">{t`Lost items`}</legend>
        {lines.map(item => <label key={item.id} className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={chosen.includes(item.id)} disabled={declare.isPending}
            onChange={event => setChosen(current => event.target.checked ? [...current, item.id] : current.filter(id => id !== item.id))} />
          {t`${ph({ productName: item.product_name })} · ${ph({ outstanding: outstanding(item) })} still out`}
        </label>)}
      </fieldset>
      <label className="grid gap-1 text-sm"><span className="font-medium text-ink">{t`Remark`}</span>
        <textarea className="desk-input min-h-20 w-full resize-y" maxLength={1000} value={remark} disabled={declare.isPending} onChange={event => setRemark(event.target.value)} /></label>
      <ErrorText message={problem || inventoryRefusalText(declare.error)} />
    </form>
  </RequestFlowDialog>;
}

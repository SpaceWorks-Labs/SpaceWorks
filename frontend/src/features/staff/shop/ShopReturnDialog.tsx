import { t } from "@lingui/core/macro";
import { useState } from "react";

import { Field, Modal } from "../../../components/ui";
import { staffShopError } from "./staffShopApi";
import { moneyTaken } from "../../shop/shopApi";
import type { ReturnRow, ShopStaffOrder } from "./staffShopOrdersApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { useOperationId } from "../eventProgramme/useOperationId";
import { CommitNumberBox } from "../../../components/ui/CommitNumber";

type Row = { quantity: number; disposition: ReturnRow["disposition"] };

/** Taking items back: per line, how many and whether they go back on the shelf or are written off. */
export function ShopReturnDialog({ open, onClose, order, pending, error, onSubmit }: {
  open: boolean; onClose: () => void; order: ShopStaffOrder; pending: boolean; error: unknown;
  onSubmit: (rows: ReturnRow[], reason: string, key: string) => void;
}) {
  const returned = (lineId: number) => order.returns.filter(row => row.line_id === lineId).reduce((sum, row) => sum + row.quantity, 0);
  const [rows, setRows] = useState<Record<number, Row>>({});
  const [reason, setReason] = useState("");
  const operationId = useOperationId();
  const chosen = Object.entries(rows).filter(([, row]) => row.quantity > 0)
    .map(([lineId, row]) => ({ line_id: Number(lineId), quantity: row.quantity, disposition: row.disposition }));
  const set = (lineId: number, patch: Partial<Row>) =>
    setRows(current => ({ ...current, [lineId]: { ...(current[lineId] ?? { quantity: 0, disposition: "restock" }), ...patch } }));
  return <Modal open={open} busy={pending} onClose={() => { if (!pending) onClose(); }} title={t`Return items`} size="xl"
    footer={<div className="flex flex-wrap justify-end gap-2">
      <button type="button" className="desk-button min-h-11" onClick={onClose} disabled={pending}>{t`Close`}</button>
      <button type="submit" form="shop-return" className="desk-button-primary min-h-11" disabled={pending || !chosen.length || !reason.trim()}>
        {pending ? <><BoxArt size={16} mono />{t`Working…`}</> : t`Record return`}</button></div>}>
    <form id="shop-return" className="grid gap-4" onSubmit={event => {
      event.preventDefault();
      if (pending || !chosen.length || !reason.trim()) return;
      onSubmit(chosen, reason.trim(), operationId([order.id, chosen, reason.trim()]));
    }}>
      {/* A waived order took no money, so no refund case opens (r6 F3); otherwise one opens only for money still owed (r7 F3). */}
      {moneyTaken(order) ? <p className="text-sm">{t`The refund is not paid here: if money is still owed to the buyer, a refund case opens for staff to approve in the Refunds tab.`}</p> : null}
      {order.lines.map(line => {
        const left = line.quantity - returned(line.id);
        const row = rows[line.id] ?? { quantity: 0, disposition: "restock" };
        return <fieldset key={line.id} className="grid gap-2 rounded-xl border border-line p-3 sm:grid-cols-[1fr_auto_auto] sm:items-end" disabled={left <= 0}>
          <legend className="sr-only">{line.label}</legend>
          <p className="min-w-0 break-words"><span className="font-semibold">{line.label}</span>
            <span className="block text-sm text-muted">{left > 0 ? t`${left} can be returned` : t`Already returned`}</span></p>
          <label className="grid gap-1 text-sm font-semibold">{t`Quantity`}<CommitNumberBox live className="desk-input min-h-11 w-24 font-normal" min={0} max={left} value={row.quantity}
              onCommit={quantity => set(line.id, { quantity })} /></label>
          <label className="grid gap-1 text-sm font-semibold">{t`Goes to`}<select className="desk-input min-h-11 font-normal" value={row.disposition}
              onChange={event => set(line.id, { disposition: event.target.value as Row["disposition"] })}>
              <option value="restock">{t`Back to stock`}</option><option value="write_off">{t`Write off`}</option></select></label>
        </fieldset>;
      })}
      <Field label={t`Reason`}><textarea className="desk-input" rows={2} value={reason} onChange={event => setReason(event.target.value)} /></Field>
      {error ? <p role="alert" className="text-sm text-danger">{staffShopError(error)}</p> : null}
    </form>
  </Modal>;
}

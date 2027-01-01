import { t } from "@lingui/core/macro";
import { useState } from "react";

import { BoxArt } from "../../../../../components/BoxSpinner";
import { Modal } from "../../../../../components/ui";
import { useUnsavedWork } from "../../../../../lib/unsavedWork";
import { useSpaceCurrency } from "../../../../../lib/useSpaceCurrency";
import { costBody, EMPTY_COST, MaintenanceCostInput, type CostValue } from "../MaintenanceCostInput";
import { useMoveWorkOrder, type WorkOrder } from "./workOrdersApi";

/** "What was done", cost and parts: closing logs the maintenance. The detail screen and My jobs share it. */
export function WorkOrderCloseDialog({ makerspaceId, order, onClose }: { makerspaceId?: number; order: WorkOrder; onClose: () => void }) {
  const move = useMoveWorkOrder();
  const [resolution, setResolution] = useState("");
  const [cost, setCost] = useState<CostValue>(EMPTY_COST);
  const currency = useSpaceCurrency(makerspaceId ?? 0, Boolean(makerspaceId && cost.cost)).currency;
  const [parts, setParts] = useState("");
  useUnsavedWork([resolution, parts].some(Boolean));
  return <Modal open title={t`Close work order`} onClose={onClose}>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault();
      move.mutate({ id: order.id, status: "done", resolution: resolution.trim(), ...costBody(cost, currency), parts_note: parts.trim() }, { onSuccess: onClose }); }}>
      <label className="eyebrow grid gap-1">{t`What was done`}<textarea className="desk-input min-h-24" value={resolution} onChange={event => setResolution(event.target.value)} autoFocus /></label>
      <MaintenanceCostInput currency={currency} value={cost} onChange={setCost} />
      <label className="eyebrow grid gap-1">{t`Parts and notes (optional)`}<textarea className="desk-input min-h-20" value={parts} onChange={event => setParts(event.target.value)} /></label>
      <p className="text-sm text-muted">{order.takes_machine_down ? t`Closing logs this as maintenance on the machine and returns it to idle.` : t`Closing logs this as maintenance on the machine.`}</p>
      {move.error ? <p role="alert" className="text-sm text-danger">{move.error.message}</p> : null}
      <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
        <button type="button" className="desk-button-ghost" onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button-success" disabled={move.isPending}>{move.isPending ? <><BoxArt size={16} mono />{t`Closing…`}</> : t`Close work order`}</button>
      </div>
    </form>
  </Modal>;
}

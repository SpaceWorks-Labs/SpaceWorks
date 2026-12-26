import { formatDate, formatDateTime } from "../../../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { DetailLayout } from "../../../../../components/layouts";
import { KeyValueCard, Modal, StatusPill } from "../../../../../components/ui";
import type { QueryState } from "../../../../../components/ui/types";
import { WorkOrderAssignee } from "./WorkOrderAssignee";
import {
  OPEN_STATUSES, PRIORITY_LABELS, STATUS_LABELS, priorityTone, statusTone, useMoveWorkOrder, type WorkOrder,
} from "./workOrdersApi";
import { costBody, EMPTY_COST, MaintenanceCostInput, type CostValue } from "../MaintenanceCostInput";
import { BoxArt } from "../../../../../components/BoxSpinner";
import { useSpaceCurrency } from "../../../../../lib/useSpaceCurrency";
import { useUnsavedWork } from "../../../../../lib/unsavedWork";

const date = (iso: string | null) => iso ? formatDateTime(iso) : t`Not yet`;

/** One work order: what it is, who has it, and the next step (start, hold, close or cancel). */
export function WorkOrderDetail({ makerspaceId, order, state, onBack }: { makerspaceId?: number; order: WorkOrder | undefined; state: QueryState; onBack: () => void }) {
  const move = useMoveWorkOrder();
  const [closing, setClosing] = useState(false);
  const open = order ? OPEN_STATUSES.includes(order.status) : false;
  const primary = !order || !open ? undefined
    : order.status === "in_progress" ? { label: t`Close work order`, onClick: () => setClosing(true) }
    : { label: order.status === "on_hold" ? t`Resume work` : t`Start work`, pending: move.isPending, onClick: () => move.mutate({ id: order.id, status: "in_progress" }) };
  const overflow = order && open ? [
    ...(order.status !== "on_hold" ? [{ label: t`Put on hold`, onClick: () => move.mutate({ id: order.id, status: "on_hold" }) }] : []),
    { label: t`Cancel work order`, tone: "danger" as const, onClick: () => move.mutate({ id: order.id, status: "cancelled" }),
      confirm: { title: t`Cancel this work order?`, message: t`It closes without logging maintenance. A machine it took down goes back to idle.`, confirmLabel: t`Cancel work order` } },
  ] : undefined;
  return <DetailLayout title={order?.title ?? t`Work order`} back={{ label: t`All work orders`, onClick: onBack }}
    identity={{ kind: "icon", icon: "Wrench", tone: "accent" }} state={order || state.status !== "ready" ? state : { status: "error", error: t`This work order is not in your scope any more.` }}
    status={order ? <><StatusPill tone={statusTone(order.status)} label={STATUS_LABELS[order.status]} />
      <StatusPill tone={priorityTone(order.priority)} label={t`Priority: ${ph({ priority: PRIORITY_LABELS[order.priority] })}`} /></> : undefined}
    meta={order ? [order.subject_label, order.due_on ? t`Due ${ph({ dueOn: formatDate(new Date(`${order.due_on}T00:00:00`)) })}` : t`No due date`] : undefined}
    actions={{ primary, overflow }}
    main={order ? <div className="grid gap-6">
      {move.error ? <p role="alert" className="text-sm text-danger">{move.error.message}</p> : null}
      {order.description ? <p className="whitespace-pre-wrap break-words">{order.description}</p> : <p className="text-sm text-muted">{t`No details given.`}</p>}
      <WorkOrderAssignee order={order} disabled={!open} />
      <KeyValueCard title={t`Record`} items={[
        { label: t`Takes the machine down`, value: order.takes_machine_down ? t`Yes, while in progress` : t`No` },
        { label: t`Opened`, value: date(order.created_at) }, { label: t`Started`, value: date(order.started_at) },
        { label: t`Closed`, value: date(order.closed_at) },
        ...(order.resolution ? [{ label: t`Resolution`, value: order.resolution }] : []),
        ...(order.log_id ? [{ label: t`Maintenance log`, value: t`Logged as entry #${ph({ entry: order.log_id })}` }] : []),
      ]} />
      {closing ? <CloseDialog makerspaceId={makerspaceId} order={order} onClose={() => setClosing(false)} /> : null}
    </div> : null} />;
}

function CloseDialog({ makerspaceId, order, onClose }: { makerspaceId?: number; order: WorkOrder; onClose: () => void }) {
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

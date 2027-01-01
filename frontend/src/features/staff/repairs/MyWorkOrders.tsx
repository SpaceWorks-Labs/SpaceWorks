import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ErrorBlock, ListRow, StatusPill } from "../../../components/ui";
import { formatDate } from "../../../lib/format";
import {
  STATUS_LABELS, statusTone, useMoveWorkOrder, useWorkOrders, type WorkOrder,
} from "../panels/machine/workOrders/workOrdersApi";
import { WorkOrderCloseDialog } from "../panels/machine/workOrders/WorkOrderCloseDialog";
import { MY_WORK_ORDERS_QUERY } from "./useAssignedRepairsTab";

/**
 * persona-fx-machines F11: the work orders assigned to me that no repair issue carries (an issue's
 * order already shows as that issue above). The server scopes the rows (`assignee=me`) and says which
 * steps it accepts (`my_moves`); start, hold and close are the Machines console's route and dialog.
 */
export function MyWorkOrders({ makerspaceId }: { makerspaceId: number }) {
  const query = useWorkOrders(makerspaceId, MY_WORK_ORDERS_QUERY);
  const move = useMoveWorkOrder();
  const [closing, setClosing] = useState<WorkOrder | null>(null);
  const rows = query.data ?? [];
  // A failed load is not "no work": say so, or a technician walks away from an assigned job.
  const status = (query.error as { status?: number } | null)?.status;
  const failed = query.isError && status !== 403 && status !== 404;
  if (!rows.length && !failed) return null;
  return <section className="grid gap-3" aria-labelledby="my-work-orders">
    <h3 id="my-work-orders" className="title-section">{t({ id: "repairs.myWorkOrders.title", message: "Work orders assigned to you" })}</h3>
    {failed ? <ErrorBlock error={query.error} resource={t`your work orders`} onRetry={() => { void query.refetch(); }} /> : null}
    {move.error ? <p role="alert" className="text-sm text-danger">{move.error.message}</p> : null}
    <ul className="grid gap-2">{rows.map(order => <li key={order.id}><ListRow title={order.title}
      identity={{ kind: "icon", icon: "Wrench", tone: "accent" }}
      meta={[order.subject_label, order.due_on ? t`Due ${ph({ dueOn: formatDate(new Date(`${order.due_on}T00:00:00`)) })}` : ""].filter(Boolean).join(" · ")}
      right={<span className="flex flex-wrap items-center gap-2">
        <StatusPill tone={statusTone(order.status)} label={STATUS_LABELS[order.status]} />
        {order.my_moves?.includes("in_progress") ? <button type="button" className="desk-button-ghost min-h-11" disabled={move.isPending}
          onClick={() => move.mutate({ id: order.id, status: "in_progress" })}>
          {order.status === "on_hold" ? t`Resume work` : t`Start work`}</button> : null}
        {order.my_moves?.includes("on_hold") ? <button type="button" className="desk-button-ghost min-h-11" disabled={move.isPending}
          onClick={() => move.mutate({ id: order.id, status: "on_hold" })}>{t`Put on hold`}</button> : null}
        {order.my_moves?.includes("done") ? <button type="button" className="desk-button-ghost min-h-11" disabled={move.isPending}
          onClick={() => setClosing(order)}>{t`Close work order`}</button> : null}
      </span>} /></li>)}</ul>
    {closing ? <WorkOrderCloseDialog order={closing} onClose={() => setClosing(null)} /> : null}
  </section>;
}

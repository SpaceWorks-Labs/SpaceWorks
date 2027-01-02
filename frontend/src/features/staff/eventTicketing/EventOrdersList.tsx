import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { Download, ShoppingBag } from "lucide-react";
import { ErrorBlock, StatusPill } from "../../../components/ui";
import { TestModeNotice } from "../paymentTestMode";
import { money } from "../../events/ticketing/ticketingApi";
import { deskSeatProblem, orderPill } from "../../events/ticketing/seatProblems";
import { EventPanelPager } from "../EventPanelPager";
import { panelEmpty, panelRow } from "../eventPanelStyles";
import { useEventOrders } from "./staffTicketingApi";
import { EventOrderDetail } from "./EventOrderDetail";
import { LogoLoader } from "../../../components/LogoLoader";
import { useReportExportDialog } from "../panels/useReportExportDialog";
import { useStepBackPage } from "../../../lib/useStepBackPage";

/** G27/G35 staff view: every order with its buyer, total and seats; unclaimed seats stay visible,
 * and a disputed payment is flagged (nothing is cancelled automatically). */
export function EventOrdersList({ eventId, makerspaceId, exportsOn = false }: { eventId: number; makerspaceId?: number; exportsOn?: boolean }) {
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number>();
  const orders = useEventOrders(eventId, page);
  useStepBackPage(orders, page, setPage);
  const rows = orders.data?.results ?? [];
  const reportExport = useReportExportDialog(makerspaceId);
  return <section className="grid gap-3" aria-label={t`Ticket orders`}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="title-section flex items-center gap-2"><ShoppingBag aria-hidden="true" size={18} />{t`Orders`}</h3>
      {exportsOn && makerspaceId ? <button type="button" className="desk-button min-h-11" disabled={!rows.length}
        onClick={() => reportExport.open("event-orders", "csv", t`Event orders`, new URLSearchParams({ subject_kind: "event", subject_id: String(eventId) }))}>
        <Download aria-hidden="true" size={16} />{t`Download orders CSV`}</button> : null}
    </div>
    <TestModeNotice makerspaceId={makerspaceId} />
    {reportExport.dialog}
    {orders.isLoading ? <LogoLoader label={t`Loading orders…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock error={orders.error} resource={t`Orders`} onRetry={() => void orders.refetch()} />
    {!orders.isLoading && !orders.error && !rows.length ? <p className={panelEmpty}>{t`No orders yet.`}</p> : null}
    <ul className="grid gap-3">{rows.map(order => {
      const unclaimed = order.seats.filter(seat => seat.status === "unclaimed");
      return <li key={order.id} className={panelRow}>
        <div className="grid min-w-0 gap-1">
          <span className="font-semibold text-ink">#{order.id} · {order.buyer_name}</span>
          <span className="text-sm text-muted">{[money(order.total, order.currency), plural(ph({ placeCount: order.seats.length }), { one: "# place", other: "# places" }),
            unclaimed.length ? t`${ph({ unclaimedCount: unclaimed.length })} not claimed yet` : ""].filter(Boolean).join(" · ")}</span>
          {unclaimed.length ? <span className="text-xs text-muted">{t`Waiting: ${ph({ unclaimed: unclaimed.map(seat => seat.attendee_email || t`no email yet`).join(", ") })}`}</span> : null}
          {order.seats.filter(seat => seat.status !== "void" && seat.seating_problem).map(seat => <span key={seat.id} className="text-sm text-ink">{deskSeatProblem(seat.seating_problem)}</span>)}
        </div>
        <span className="flex flex-wrap gap-2">
          {order.payment_disputed ? <StatusPill label={t`Payment disputed`} tone="danger" /> : null}
          <StatusPill {...orderPill(order)} />
          <button type="button" className="desk-button min-h-11" aria-label={t`View order #${ph({ orderId: order.id })}`} onClick={() => setOpen(order.id)}>{t`View`}</button>
        </span>
      </li>;
    })}</ul>
    {open ? <EventOrderDetail orderId={open} onClose={() => setOpen(undefined)} /> : null}
    <EventPanelPager page={page} setPage={setPage} count={orders.data?.count} previous={orders.data?.previous} next={orders.data?.next} />
  </section>;
}

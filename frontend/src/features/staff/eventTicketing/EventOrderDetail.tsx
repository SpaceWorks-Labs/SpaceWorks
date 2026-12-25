import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Callout, ConfirmDialog, ErrorText, KeyValueCard, Modal, RelativeTime, StatusPill } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { money } from "../../events/ticketing/ticketingApi";
import { deskPlaceMoney, deskSeatProblem, orderPill, paidNotSeated } from "../../events/ticketing/seatProblems";
import { giveBackPlace, type StaffOrder } from "./staffTicketingApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";

const SEAT_LABEL: Record<string, string> = { unclaimed: t`Not claimed yet`, claimed: t`Claimed`, void: t`Void` };

/** One order as the organiser sees it (`GET admin/event-orders/{id}/`, the event's manage_registrations grant). */
export function EventOrderDetail({ orderId, onClose }: { orderId: number; onClose: () => void }) {
  const order = useQuery({ queryKey: ["staff-event-order", orderId], retry: false,
    queryFn: () => staffRequest<StaffOrder>(`/admin/event-orders/${orderId}/`) });
  const row = order.data;
  const client = useQueryClient();
  const [returning, setReturning] = useState<number>();
  const giveBack = useMutation({ mutationFn: (seatId: number) => giveBackPlace(orderId, seatId),
    onSuccess: async saved => {
      client.setQueryData(["staff-event-order", orderId], saved);
      setReturning(undefined);
      await Promise.all([["event"], ["refund-cases"]].map(queryKey => client.invalidateQueries({ queryKey })));
    },
    // Somebody may have taken the place meanwhile: show the order as it is now behind the refusal.
    onError: () => void order.refetch() });
  const chosen = row?.seats.find(seat => seat.id === returning);
  const chosenMoney = row?.place_money?.find(place => place.seat_id === returning);
  return <Modal open onClose={onClose} title={t`Order #${orderId}`} size="xl">
    {order.isLoading ? <LogoLoader label={t`Loading order…`} size={48} className="min-h-16 py-3" /> : null}
    {order.error ? <ErrorText message={order.error.message} onRetry={isRetryable(order.error) ? () => void order.refetch() : undefined} /> : null}
    {row ? <div className="grid gap-4">
      <div className="flex flex-wrap gap-2">
        <StatusPill {...orderPill(row)} />
        {row.payment_disputed ? <StatusPill label={t`Payment disputed`} tone="danger" /> : null}
      </div>
      {paidNotSeated(row) ? <Callout size="banner" tone="warn" lead={t`Paid, but nobody has a place yet.`}
        body={t`The server tries again every few minutes. Until then these people are not on the guest list.`} /> : null}
      <KeyValueCard title={t`Order`} items={[
        { label: t`Buyer`, value: row.buyer_name },
        { label: t`Event`, value: row.event_title },
        { label: t`Placed`, value: <RelativeTime date={row.created_at} /> },
        { label: t`Paid`, value: row.paid_at ? <RelativeTime date={row.paid_at} /> : t`Not paid` },
        { label: t`Subtotal`, value: money(row.subtotal, row.currency) },
        ...(Number(row.discount_total) ? [{ label: t`Discount`, value: money(row.discount_total, row.currency) }] : []),
        ...(Number(row.fee_total) ? [{ label: t`Fees`, value: money(row.fee_total, row.currency) }] : []),
        { label: t`Total`, value: money(row.total, row.currency) },
      ]} />
      <section className="grid gap-2" aria-label={t`Order lines`}>
        <h3 className="title-section">{t`Lines`}</h3>
        <ul className="grid gap-1 text-sm">{row.lines.map(line => <li key={line.id} className="flex justify-between gap-3">
          <span className="text-ink">{line.quantity} × {line.label}</span><span className="text-muted">{money(line.line_total, row.currency)}</span>
        </li>)}</ul>
      </section>
      <section className="grid gap-2" aria-label={t`Places`}>
        <h3 className="title-section">{t`Places`}</h3>
        {row.seats.length ? <ul className="grid gap-1 text-sm">{row.seats.map(seat => <li key={seat.id} className="grid gap-0.5">
          <span className="flex justify-between gap-3"><span className="min-w-0 break-words text-ink">{seat.attendee_email || t`No email yet`}</span>
            <span className="text-muted">{SEAT_LABEL[seat.status] ?? seat.status}</span></span>
          {seat.status !== "void" && seat.seating_problem ? <span className="text-ink">{deskSeatProblem(seat.seating_problem, seat.status)}</span> : null}
          {seat.status === "unclaimed" && row.status === "paid" ? <button type="button" className="desk-button min-h-11 justify-self-start"
            aria-label={seat.attendee_email ? t`Give this place back: ${ph({ attendee: seat.attendee_email })}` : t`Give this place back`}
            onClick={() => { giveBack.reset(); setReturning(seat.id); }}>{t`Give this place back`}</button> : null}
        </li>)}</ul> : <p className="text-sm text-muted">{t`No places on this order.`}</p>}
      </section>
    </div> : null}
    <ConfirmDialog open={returning !== undefined} title={t`Give this place back?`} confirmLabel={t`Give the place back`} tone="danger"
      message={t`Nobody can take this place any more, and it is free for somebody else. What is still owed for it goes to the refunds to decide: no money moves until somebody approves it. The other places of this order stay as they are.`}
      pending={giveBack.isPending} error={giveBack.error} onCancel={() => setReturning(undefined)}
      onConfirm={() => { if (returning !== undefined) giveBack.mutate(returning); }}>
      {chosen ? <p className="break-words text-sm text-ink">{chosen.attendee_email || t`No email yet`}</p> : null}
      {row && chosenMoney ? <p className="text-sm text-ink">{deskPlaceMoney(chosenMoney, row.currency)}</p> : null}
    </ConfirmDialog>
  </Modal>;
}

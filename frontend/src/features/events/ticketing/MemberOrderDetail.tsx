import { safeExternalUrl } from "../../../lib/urlSafety";
import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { Users } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { DetailLayout } from "../../../components/layouts";
import { ErrorText, StatusPill } from "../../../components/ui";
import { useTenantPath } from "../../../lib/tenant";
import { StructuredApiError } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { MemberAuthPanel } from "../../members/MemberAuthPanel";
import { shopError } from "./EventTicketShop";
import { buyerSeatProblem, orderPill, paidNotSeated } from "./seatProblems";
import { useOwnSeatClaim } from "./useOwnSeatClaim";
import { PayNextStep } from "../../payments/PayNextStep";
import {
  assignAttendees, cancelOrder, chaseAttendees, fetchOrder, money, ticketingKeys,
  type TicketOrder,
} from "./ticketingApi";

function SeatRow({ seat, order, onAssign, onClaim, busy }: {
  seat: TicketOrder["seats"][number]; order: TicketOrder; busy: boolean;
  onAssign: (seatId: number, email: string) => void; onClaim: (seatId: number) => void;
}) {
  const [email, setEmail] = useState(seat.attendee_email);
  const editable = seat.status === "unclaimed" && order.status !== "cancelled" && order.status !== "expired";
  // screens-05-r2 F8: a paid place nobody ever took was ended because it could not be given; its price is with the team.
  const problem = seat.status === "unclaimed" ? buyerSeatProblem(seat.seating_problem)
    : seat.status === "void" && !seat.claimed_at && order.status === "paid" && Number(order.total) > 0
      ? seat.refund_waiting ? t`This place was paid but could not be given. The event team has its refund to review. You do not need to pay again.`
        : t`This place was given back. Ask the event team about your money.` : "";
  return <li className="grid gap-2 rounded-card border border-line p-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <span className="min-w-0 break-all text-sm font-semibold text-ink">{seat.attendee_email || t`No one named yet`}</span>
      <StatusPill label={seat.status === "claimed" ? t`Claimed` : seat.status === "void" ? t`Cancelled` : seat.invited_at ? t`Invited` : t`Unclaimed`}
        tone={seat.status === "claimed" ? "success" : seat.status === "void" ? "neutral" : "warn"} />
    </div>
    {problem ? <p className="text-sm text-ink">{problem}</p> : null}
    {editable ? <form className="flex flex-wrap gap-2" onSubmit={event => { event.preventDefault(); onAssign(seat.id, email); }}>
      <label className="sr-only" htmlFor={`seat-${seat.id}`}>{t`Attendee email`}</label>
      <input id={`seat-${seat.id}`} className="desk-input min-w-0 flex-1" type="email" value={email}
        placeholder="attendee@example.com" onChange={event => setEmail(event.target.value)} />
      <button className="desk-button" type="submit" disabled={busy}>{t`Save`}</button>
      {order.status === "paid" ? <button className="desk-button" type="button" disabled={busy} onClick={() => onClaim(seat.id)}>{t`This one is mine`}</button> : null}
    </form> : null}
  </li>;
}

/** Each person is reminded at most once a day, so a press may send nothing: say what really happened (screens-05-r2 F7). */
function remindersText(sent: number) {
  return sent > 0 ? plural(sent, { one: "# reminder sent.", other: "# reminders sent." })
    : t`No reminder sent: everyone was reminded in the last 24 hours.`;
}

/** One order: lines, total, seats and who claimed them; name people, chase them or abandon an unpaid order. */
export function MemberOrderDetail({ makerspaceId, orderId, makerspaceSlug }: { makerspaceId: number; orderId: number; makerspaceSlug: string }) {
  const queryClient = useQueryClient();
  const tenantPath = useTenantPath(makerspaceSlug);
  const key = ticketingKeys.order(makerspaceId, orderId);
  const order = useQuery({ queryKey: key, enabled: Boolean(makerspaceId), queryFn: () => fetchOrder(makerspaceId, orderId), retry: false });
  const refresh = (next?: TicketOrder) => {
    if (next) queryClient.setQueryData(key, next); else void queryClient.invalidateQueries({ queryKey: key });
    void queryClient.invalidateQueries({ queryKey: ticketingKeys.orders(makerspaceId) });
  };
  const [action, setAction] = useState<"assign" | "chase" | "cancel" | "claim">();
  const assign = useMutation({ onMutate: () => setAction("assign"), mutationFn: ({ seatId, email }: { seatId: number; email: string }) =>
    assignAttendees(makerspaceId, orderId, { [String(seatId)]: email }), onSuccess: refresh });
  const chase = useMutation({ onMutate: () => setAction("chase"), mutationFn: () => chaseAttendees(makerspaceId, orderId), onSuccess: refresh });
  const cancel = useMutation({ onMutate: () => setAction("cancel"), mutationFn: () => cancelOrder(makerspaceId, orderId), onSuccess: refresh });
  const { claim, form: claimForm } = useOwnSeatClaim(makerspaceId, orderId, () => setAction("claim"), () => refresh());
  const current = order.data;
  const checkoutUrl = safeExternalUrl(current?.checkout_url);
  const seating = Boolean(current && paidNotSeated(current));
  const unseated = current?.status === "unfulfilled" && ["paid_online", "paid_offline"].includes(current.payment_status ?? "");
  const error = action ? { assign, chase, cancel, claim }[action].error : null;
  const done = action === "chase" && chase.isSuccess ? remindersText(chase.data.reminders_sent) : action === "assign" && assign.isSuccess ? t`Attendee saved.`
    : action === "claim" && claim.isSuccess ? t`This place is now yours.` : "";
  const busy = assign.isPending || chase.isPending || cancel.isPending || claim.isPending;
  // The order email links here: sign in on this same page, then the order opens (screens-05 F4).
  if (order.error instanceof StructuredApiError && order.error.status === 401) {
    return <MemberAuthPanel makerspaceSlug={makerspaceSlug} onAuthenticated={() => { void order.refetch(); }} />;
  }
  return <DetailLayout standalone back={{ label: t`My orders`, href: tenantPath("member/orders") }} title={current?.event_title ?? t`Order`}
    state={order.isLoading ? { status: "loading" } : order.error ? { status: "error", error: shopError(order.error),
      // Decision 588: only an outage offers Retry; a refusal keeps the "My orders" way back.
      onRetry: isRetryable(order.error) ? () => { void order.refetch(); } : undefined } : { status: "ready" }}
    status={current ? <StatusPill {...orderPill(current)} /> : null}
    meta={current ? [t`Order #${ph({ id: current.id })}`, money(current.total, current.currency)] : []}
    banner={current?.payment_disputed ? { size: "banner", tone: "warn", lead: t`This payment is disputed with the card provider.` }
      : seating ? { size: "banner", tone: "success", lead: t`We have your payment. Your places are being confirmed.`,
        body: t`You do not need to pay again. If nothing changes within an hour, ask the event team.` }
      : unseated ? { size: "banner", tone: "warn", lead: t`You paid, but the places were gone.`,
        body: t`The event team has your refund to review. You do not need to pay again.` } : undefined}
    actions={current?.status === "pending" && !seating ? {
      // UIUX-AUDIT-1.0.0 (UX-A): with no online rail the order is recorded as money owed; say where to pay, never a dead end.
      primary: checkoutUrl ? { label: t`Pay now`, href: checkoutUrl, external: true } : { label: t`See how to pay`, href: tenantPath("member/payments") },
      overflow: [{ label: t`Abandon this order`, tone: "danger", onClick: () => cancel.mutate(),
        confirm: { title: t`Abandon this order?`, message: t`Its places go back on sale.`, confirmLabel: t`Abandon` } }] }
      : current?.status === "paid" && current.seats.some(seat => seat.status === "unclaimed" && seat.attendee_email) ? { secondary: { label: t`Remind people to claim`, onClick: () => chase.mutate(), pending: chase.isPending } } : undefined}
    main={current ? <div className="grid gap-6">
      <p role="status" className={done ? "text-sm" : "sr-only"}>{done}</p>
      {error ? <ErrorText message={shopError(error)} /> : null}
      {current.status === "pending" && !checkoutUrl && !seating ? <PayNextStep paymentsHref={tenantPath("member/payments")} /> : null}
      <section className="grid gap-2"><h2 className="eyebrow">{t`What you bought`}</h2>
        <dl className="grid gap-1 text-sm">{current.lines.map(line => <div key={line.id} className="flex justify-between gap-4">
          <dt>{line.label}{line.quantity > 1 ? ` × ${line.quantity}` : ""}</dt><dd className="tabular-nums">{money(line.line_total, current.currency)}</dd></div>)}
          {Number(current.fee_total) > 0 ? <div className="flex justify-between gap-4"><dt>{t`Booking fee`}</dt><dd className="tabular-nums">{money(current.fee_total, current.currency)}</dd></div> : null}
          <div className="flex justify-between gap-4 border-t border-line pt-1 font-semibold text-ink"><dt>{t`Total`}</dt><dd className="tabular-nums">{money(current.total, current.currency)}</dd></div>
        </dl></section>
      <section className="grid gap-2"><h2 className="flex items-center gap-2 eyebrow"><Users aria-hidden="true" size={16} />{t`Places`}</h2>
        <ul className="grid gap-2">{current.seats.map(seat => <SeatRow key={seat.id} seat={seat} order={current} busy={busy}
          onAssign={(seatId, email) => assign.mutate({ seatId, email })} onClaim={seatId => claim.mutate(seatId)} />)}</ul>
        {claimForm}
      </section>
    </div> : null} />;
}

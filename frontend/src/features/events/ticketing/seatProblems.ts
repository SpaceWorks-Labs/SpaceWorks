import { ph, t } from "@lingui/core/macro";
import { ORDER_STATUS, money, type OrderRefundState, type OrderSeat, type TicketOrder } from "./ticketingApi";

/** Decision 2265: why a paid place is still empty, in the words of the person who bought it. */
export function buyerSeatProblem(problem: OrderSeat["seating_problem"]) {
  switch (problem) {
    case "": case undefined: return "";
    case "answers_needed": return t`The event asks a few questions first. Choose “This one is mine” to answer them and take this place.`;
    case "already_registered": return t`This person already has a place at the event. Name someone else for this one.`;
    case "contact_taken": return t`This email address is already on the event's list under another entry. Ask the event team to sort it out.`;
    case "email_missing": return t`Your account has no email address. Add one in your profile, then choose “This one is mine”.`;
    case "not_allowed": return t`The event does not admit this account at the moment. Ask the event team.`;
    case "refunded": return t`Money for this order was given back, so this place is not taken for you any more. Ask the event team if you still want to come.`;
    case "closed": return t`The event is over or not published, so this place could not be taken. Ask the event team about your money.`;
    default: return t`This place is paid, but it could not be confirmed yet. Try again in a few minutes, or ask the event team.`;
  }
}

/** What happened to the money of a paid place that ended before anybody took it (B25-r9 F6). */
export function endedPlaceMoney(refund: OrderRefundState | null | undefined, currency: string) {
  const amount = refund?.amount ? money(refund.amount, currency) : "";
  switch (refund?.state) {
    case "waiting": return t`This place was paid but could not be given. The event team has its refund to review. You do not need to pay again.`;
    case "sent": return t`This place was given back. ${ph({ amount })} is on its way back to you.`;
    case "paid": return t`This place was given back. ${ph({ amount })} was paid back to you.`;
    case "declined": return t`This place was given back. The event team declined the refund for it.`;
    default: return t`This place was given back. Ask the event team about your money.`;
  }
}

/** The same for a whole order that was paid and could not be seated. */
export function unseatedOrderMoney(refund: OrderRefundState | null | undefined, currency: string) {
  const amount = refund?.amount ? money(refund.amount, currency) : "";
  switch (refund?.state) {
    case "waiting": return t`The event team has your refund to review. You do not need to pay again.`;
    case "sent": return t`${ph({ amount })} is on its way back to you. You do not need to pay again.`;
    case "paid": return t`${ph({ amount })} was paid back to you. You do not need to pay again.`;
    case "declined": return t`The event team declined the refund. You do not need to pay again.`;
    default: return t`Ask the event team about your money. You do not need to pay again.`;
  }
}

/** The same reason for the event team, with what they can do about it. */
export function deskSeatProblem(problem: OrderSeat["seating_problem"], status: OrderSeat["status"] = "unclaimed") {
  switch (problem) {
    case "": case undefined: return "";
    case "answers_needed": return t`Waiting for answers: the person still has to answer the event's questions.`;
    case "already_registered": return t`This person already has a place. The buyer can name someone else.`;
    case "contact_taken": return t`Another guest on the list has the same email address. Cancel or correct that entry.`;
    case "email_missing": return t`The buyer's account has no email address. Ask them to add one.`;
    case "not_allowed": return t`The event does not admit this account. Check who may register, and the person's membership.`;
    case "refunded": return status === "claimed"
      ? t`Money for this place was given back, so this person is not confirmed by itself. If they are not coming, decline the registration.`
      : t`Money for this place was given back, so it is no longer filled by itself. While part of the money is left, the buyer can still take it in My orders. To free it for somebody else, give it back.`;
    case "closed": return t`The event is over or not published. Decide with the buyer about a refund.`;
    default: return t`Paid, but not on the guest list yet. A buyer's own place is tried again every 15 minutes.`;
  }
}

/** What giving an empty place back leads to, before anybody presses the button. */
export function deskPlaceMoney(place: { price: string; returned: string; owed: string; unknown: string }, currency: string) {
  const [price, returned, owed, unknown] = [place.price, place.returned, place.owed, place.unknown].map(value => money(value, currency));
  if (Number(place.owed) >= Number(place.price)) return t`A refund of ${ph({ owed })} for this place goes to the refunds to decide.`;
  if (Number(place.unknown) > 0) return t`This place cost ${ph({ price })}. ${ph({ unknown })} of this order was already returned without saying for which place, so ${ph({ owed })} goes to the refunds to decide. If that money was meant for another place, refund the rest from the payment.`;
  return Number(place.owed) > 0
    ? t`This place cost ${ph({ price })} and ${ph({ returned })} was already returned for it. The other ${ph({ owed })} goes to the refunds to decide.`
    : t`This place cost ${ph({ price })} and its money was already returned or waits for a decision. Nothing more is owed for it.`;
}

/** The money arrived and the order is still open: nothing more to pay, the places are being confirmed. */
export const paidNotSeated = (order: Pick<TicketOrder, "status" | "payment_status">) =>
  order.status === "pending" && ["paid_online", "paid_offline", "waived"].includes(order.payment_status ?? "");

/** The status shown for an order; a paid order whose places are not confirmed never reads "Awaiting payment". */
export const orderPill = (order: Pick<TicketOrder, "status" | "payment_status">) =>
  paidNotSeated(order) ? { label: t`Paid, being confirmed`, tone: "warn" as const } : ORDER_STATUS[order.status];

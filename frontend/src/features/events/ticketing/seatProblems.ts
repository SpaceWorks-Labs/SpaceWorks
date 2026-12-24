import { t } from "@lingui/core/macro";
import { ORDER_STATUS, type OrderSeat, type TicketOrder } from "./ticketingApi";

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

/** The same reason for the event team, with what they can do about it. */
export function deskSeatProblem(problem: OrderSeat["seating_problem"]) {
  switch (problem) {
    case "": case undefined: return "";
    case "answers_needed": return t`Waiting for answers: the person still has to answer the event's questions.`;
    case "already_registered": return t`This person already has a place. The buyer can name someone else.`;
    case "contact_taken": return t`Another guest on the list has the same email address. Cancel or correct that entry.`;
    case "email_missing": return t`The buyer's account has no email address. Ask them to add one.`;
    case "not_allowed": return t`The event does not admit this account. Check who may register, and the person's membership.`;
    case "refunded": return t`Money for this order was given back, so this place is no longer filled by itself. Give it back to free it for somebody else.`;
    case "closed": return t`The event is over or not published. Decide with the buyer about a refund.`;
    default: return t`Paid, but not on the guest list yet. A buyer's own place is tried again every 15 minutes.`;
  }
}

/** The money arrived and the order is still open: nothing more to pay, the places are being confirmed. */
export const paidNotSeated = (order: Pick<TicketOrder, "status" | "payment_status">) =>
  order.status === "pending" && ["paid_online", "paid_offline", "waived"].includes(order.payment_status ?? "");

/** The status shown for an order; a paid order whose places are not confirmed never reads "Awaiting payment". */
export const orderPill = (order: Pick<TicketOrder, "status" | "payment_status">) =>
  paidNotSeated(order) ? { label: t`Paid, being confirmed`, tone: "warn" as const } : ORDER_STATUS[order.status];

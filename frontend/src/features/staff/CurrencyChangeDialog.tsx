import { t } from "@lingui/core/macro";

import { ConfirmDialog } from "../../components/ui";
import type { StructuredApiError } from "../../lib/api";

/** The server's refusal for a currency change while prices are stored (409). */
export function needsCurrencyConfirmation(error: unknown): error is StructuredApiError {
  return error instanceof Error && (error as StructuredApiError).code === "currency_change_confirmation_required";
}

function kindLabel(kind: string) {
  const labels: Record<string, string> = {
    default_prices: t({ id: "payments.currency.default_prices", message: "Default prices" }),
    item_prices: t({ id: "payments.currency.item_prices", message: "Item prices" }),
    discounts: t({ id: "payments.currency.discounts", message: "Discounts" }),
    loan_charges: t({ id: "payments.currency.loan_charges", message: "Loan deposit and late fees" }),
    item_deposits: t({ id: "payments.currency.item_deposits", message: "Item deposits" }),
    bookable_spaces: t({ id: "payments.currency.bookable_spaces", message: "Rooms and resources" }),
    machine_rates: t({ id: "payments.currency.machine_rates", message: "Machine rates" }),
    materials: t({ id: "payments.currency.materials", message: "Materials" }),
    events: t({ id: "payments.currency.events", message: "Events" }),
    event_series: t({ id: "payments.currency.event_series", message: "Event series" }),
    ticket_types: t({ id: "payments.currency.ticket_types", message: "Ticket types" }),
    pass_types: t({ id: "payments.currency.pass_types", message: "Passes" }),
    event_addons: t({ id: "payments.currency.event_addons", message: "Event add-ons" }),
    promo_codes: t({ id: "payments.currency.promo_codes", message: "Promo codes" }),
    hackathon_fees: t({ id: "payments.currency.hackathon_fees", message: "Hackathon fees and deposits" }),
    event_booking_fees: t({ id: "payments.currency.event_booking_fees", message: "Event booking and cancellation fees" }),
    venue_fees: t({ id: "payments.currency.venue_fees", message: "Venue fees not charged yet" }),
    quote_thresholds: t({ id: "payments.currency.quote_thresholds", message: "Amounts above which a job needs a quote" }),
    prize_tax_threshold: t({ id: "payments.currency.prize_tax_threshold", message: "Prize tax threshold" }),
    donation_amounts: t({ id: "payments.currency.donation_amounts", message: "Donation amounts" }),
    waiting_quotes: t({ id: "payments.currency.waiting_quotes", message: "Waiting registrations with a quoted price (quote them again)" }),
    prizes: t({ id: "payments.currency.prizes", message: "Hackathon prizes" }),
    shop_variants: t({ id: "payments.currency.shop_variants", message: "Shop prices" }),
    day_passes: t({ id: "payments.currency.day_passes", message: "Day passes" }),
    cancellation_fees: t({ id: "payments.currency.cancellation_fees", message: "Cancellation fees" }),
    membership_dues: t({ id: "payments.currency.membership_dues", message: "Membership dues" }),
    volunteer_credit: t({ id: "payments.currency.volunteer_credit", message: "Volunteer credit" }),
  };
  return labels[kind] ?? t({ id: "payments.currency.other_prices", message: "Other prices" });
}

/** Asks staff to confirm that stored amounts are kept and read in the new currency. */
export function CurrencyChangeDialog({ error, pending, onConfirm, onCancel }: {
  error: unknown; pending: boolean; onConfirm: () => void; onCancel: () => void;
}) {
  if (!needsCurrencyConfirmation(error)) return null;
  const body = error.body as { currency_from?: string; currency_to?: string; affected?: { kind: string; count: number }[] };
  const from = String(body.currency_from ?? "").toUpperCase();
  const to = String(body.currency_to ?? "").toUpperCase();
  return <ConfirmDialog open tone="danger" pending={pending} onConfirm={onConfirm} onCancel={onCancel}
    title={t({ id: "payments.currency.confirm_title", message: "Change the currency?" })}
    confirmLabel={t({ id: "payments.currency.confirm_action", message: "Change currency" })}
    message={t({ id: "payments.currency.confirm_message",
      message: `Stored prices are not converted. An amount of 500 ${from} becomes 500 ${to}. Check these prices after the change.` })}>
    <ul className="list-disc pl-5 text-sm text-ink">
      {(body.affected ?? []).map(row => <li key={row.kind}>{kindLabel(row.kind)}: {row.count}</li>)}
    </ul>
  </ConfirmDialog>;
}

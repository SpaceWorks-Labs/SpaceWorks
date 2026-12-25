import { t } from "@lingui/core/macro";
import { ScreenHelp } from "../../help/HelpLink";
import { EventDisclosure } from "../EventDisclosure";
import { EventAddonsEditor } from "./EventAddonsEditor";
import { EventOrdersList } from "./EventOrdersList";
import { EventRefundPolicyForm } from "./EventRefundPolicyForm";
import { EventSalesRules } from "./EventSalesRules";
import { EventVenueFeeForm } from "./EventVenueFeeForm";
import { TicketOrderOptions } from "./TicketOrderOptions";
import { useStaffChargesOn } from "../useStaffChargesOn";

/** Paid ticketing v2 in the event drawer's Tickets section. Each tool shows only while its switch is on;
 * money policy (refund override, venue fee) only for the space's event managers. */
export function EventOrderTools({ eventId, features, manager, disabled = false, makerspaceId, exportsOn = false, currency, approval = false }: {
  /** The event's charge currency (shared money formatter). */
  currency?: string;
  /** Staff approve every sign-up of this event. */
  approval?: boolean;
  eventId: number; features: string[]; manager: boolean; disabled?: boolean;
  /** Parity C24: the orders CSV needs the space (report route) and the `reports.event_exports` switch. */
  makerspaceId?: number; exportsOn?: boolean;
}) {
  // #184: with event charges off nothing is sold, so only the order history stays; every money tool hides.
  const chargesOn = useStaffChargesOn("events");
  const on = (key: string) => features.includes(key) && (chargesOn || key === "events.orders");
  if (!on("events.orders") && !on("events.refund_override") && !on("events.venue_fees")) return null;
  return <section className="grid gap-4" aria-label={t`Ticket orders and money`}>
    <ScreenHelp screen="events.orders" />
    {on("events.orders") ? <>
      <EventOrdersList eventId={eventId} makerspaceId={makerspaceId} exportsOn={exportsOn} />
      {chargesOn ? <><EventDisclosure title={t`Ticket order options`}><TicketOrderOptions eventId={eventId} disabled={disabled} /></EventDisclosure>
      <EventDisclosure title={t`Sales rules`}><EventSalesRules eventId={eventId} transfers={on("events.transfers")} approval={approval} disabled={disabled} /></EventDisclosure></>
        : <p className="text-sm text-muted">{t`Event charges are off in this space, so events are free.`}</p>}
    </> : null}
    {on("events.addons") ? <EventDisclosure title={t`Add-ons`}><EventAddonsEditor eventId={eventId} disabled={disabled} currency={currency} /></EventDisclosure> : null}
    {manager && on("events.refund_override") ? <EventDisclosure title={t`Refund policy`}><EventRefundPolicyForm eventId={eventId} disabled={disabled} /></EventDisclosure> : null}
    {manager && on("events.venue_fees") ? <EventDisclosure title={t`Venue fee`}><EventVenueFeeForm eventId={eventId} disabled={disabled} /></EventDisclosure> : null}
  </section>;
}

import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Modal } from "../../components/ui";
import type { PublicEventDetail } from "../events/eventTicketTypes";
import { EventRegistrationForm } from "./EventRegistrationForm";
import { eventIsOrderable } from "./PublicEventCard";
import { memberRequest, StructuredApiError } from "../../lib/api";
import { tenantPath, useOptionalTenant } from "../../lib/tenant";
import { useChargesOn } from "../../lib/charges";
import { TicketShopEntry } from "../events/ticketing/TicketShopEntry";

type OwnMemberships = { memberships: { makerspace: { slug: string }; membership_status: string }[] };

/** Decision 2150: is the visitor an active member here? `false` when signed out or not a member;
 * `undefined` while unknown or on an outage, so the ordinary flow shows and the server still decides. */
export function useActiveMemberHere(makerspaceSlug: string, enabled: boolean) {
  const memberships = useQuery({ queryKey: ["member", "memberships"], enabled, retry: false,
    queryFn: () => memberRequest<OwnMemberships>("/memberships/me") });
  if (!enabled) return undefined;
  if (memberships.error instanceof StructuredApiError && memberships.error.status === 401) return false;
  return memberships.data?.memberships.some(row => row.makerspace.slug === makerspaceSlug && row.membership_status === "active");
}

export function EventRegistrationEntry({ event, makerspaceSlug, organisation, ordersEnabled = false }: { event: PublicEventDetail; makerspaceSlug: string; organisation: string; ordersEnabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const chargesOn = useChargesOn("events", makerspaceSlug);
  // Release 2 L6: spaces selling ticket orders get the order shop for open, no-approval events. With event
  // charges off (#184) the same shop runs free: no prices, and the order settles without a payment step.
  const orderable = eventIsOrderable(event, ordersEnabled);
  const mode = useOptionalTenant()?.mode ?? "central";
  const member = useActiveMemberHere(makerspaceSlug, event.registration_audience === "members");
  const paid = chargesOn && (Number(event.payment_amount) > 0 || Boolean(event.ticket_types?.some(ticket => Number(ticket.amount) > 0)));
  const label = event.registration_requires_approval ? t`Apply` : event.availability === "Full" ? t`Join waitlist` : t`Register`;
  // A members-only event offers a signed-out visitor or a non-member the way in, not a Register button that refuses.
  if (member === false) return <div className="grid gap-3">
    <p className="text-sm text-muted">{t`This event is for members of ${organisation}.`}</p>
    <a className="desk-button-brand w-full" href={tenantPath(mode, makerspaceSlug, "member?mode=signup")}>{t`Become a member`}</a>
  </div>;
  const form = <EventRegistrationForm makerspaceSlug={makerspaceSlug} publicToken={event.public_token}
    waitlist={event.availability === "Full"} approvalRequired={event.registration_requires_approval}
    customForm={event.custom_form} audience={event.registration_audience} tickets={event.ticket_types}
    ticketRequired={event.ticket_selection_required} promoEnabled={event.promo_codes_enabled} currency={event.currency} organisation={organisation}
    paymentsHref={paid ? tenantPath(mode, makerspaceSlug, "member/payments") : ""} />;
  if (orderable) return <TicketShopEntry makerspaceSlug={makerspaceSlug} publicToken={event.public_token} free={!chargesOn} />;
  if ((event.ticket_selection_required && !event.ticket_types?.length) || (!event.custom_form && !event.ticket_types?.length && !event.promo_codes_enabled && event.registration_audience !== "invite")) return form;
  return <><button hidden={open} className="desk-button-brand w-full" type="button" onClick={() => setOpen(true)}>{label}</button>
    <Modal open={open} onClose={() => setOpen(false)} title={event.title} footer={<button className="desk-button" type="button" onClick={() => setOpen(false)}>{t`Close form`}</button>}>
      {form}
    </Modal></>;
}

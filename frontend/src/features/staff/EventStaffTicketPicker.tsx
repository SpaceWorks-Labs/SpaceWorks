import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { eventOptions, ticketPrice } from "./eventTicketingApi";
import type { StaffTicket } from "./eventTicketingApi";
import { useStaffChargesOn } from "./useStaffChargesOn";

// P6-F13: the same audience words and price format as the ticket list (EventTicketRow), never raw codes.
const ticketOptionText = (ticket: StaffTicket, chargesOn: boolean, currency?: string) =>
  [ticket.name, ...(chargesOn ? [ticketPrice(ticket.amount, currency)] : []), ticket.audience === "member" ? t`Active members` : t`All accounts`].join(" · ");

type DeskTicket = StaffTicket & { purpose?: string; is_hidden?: boolean };

/** r2 F4: why the desk cannot use a ticket type right now, in the server's terms (events/ticketing.py); null when it can. */
function unavailableReason(ticket: DeskTicket, now: number): string | null {
  if (ticket.is_hidden) return t`hidden, needs an access code`;
  if (ticket.sales_start_at && Date.parse(ticket.sales_start_at) > now) return t`not on sale yet`;
  if (ticket.sales_end_at && Date.parse(ticket.sales_end_at) <= now) return t`sales ended`;
  return null;
}

export function EventStaffTicketPicker({ eventId, value, onChange, currency }: {
  eventId: number; value: string; onChange: (value: string) => void; currency?: string;
}) {
  const chargesOn = useStaffChargesOn("events");
  const rows = useQuery({ queryKey: ["event", eventId, "ticket-types", "all"], queryFn: () => eventOptions<DeskTicket>(`/admin/events/${eventId}/ticket-types/`) });
  // Switched-off and contributor types are never offered; the server stays the authority for the rest.
  const usable = (rows.data ?? []).filter((ticket) => ticket.is_active !== false && ticket.purpose !== "contributor");
  const now = Date.now();
  return <label className="grid gap-1 text-sm">{t`Ticket type`}<select className="desk-input" value={value} onChange={(e) => onChange(e.target.value)}><option value="">{t`Choose a ticket`}</option>{usable.map((ticket) => {
    const reason = unavailableReason(ticket, now);
    return <option key={ticket.id} value={ticket.id} disabled={reason !== null}>{reason ? `${ticketOptionText(ticket, chargesOn, currency)} (${reason})` : ticketOptionText(ticket, chargesOn, currency)}</option>;
  })}</select>{rows.error ? <span role="alert">{rows.error.message}</span> : null}</label>;
}

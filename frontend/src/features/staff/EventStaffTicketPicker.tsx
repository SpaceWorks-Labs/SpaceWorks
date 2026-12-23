import { t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { eventOptions, ticketPrice } from "./eventTicketingApi";
import type { StaffTicket } from "./eventTicketingApi";
import { useStaffChargesOn } from "./useStaffChargesOn";

// P6-F13: the same audience words and price format as the ticket list (EventTicketRow), never raw codes.
const ticketOptionText = (ticket: StaffTicket, chargesOn: boolean, currency?: string) =>
  [ticket.name, ...(chargesOn ? [ticketPrice(ticket.amount, currency)] : []), ticket.audience === "member" ? t`Active members` : t`All accounts`].join(" · ");

export function EventStaffTicketPicker({ eventId, value, onChange, currency }: {
  eventId: number; value: string; onChange: (value: string) => void; currency?: string;
}) {
  const chargesOn = useStaffChargesOn("events");
  const rows = useQuery({ queryKey: ["event", eventId, "ticket-types", "all"], queryFn: () => eventOptions<StaffTicket>(`/admin/events/${eventId}/ticket-types/`) });
  return <label className="grid gap-1 text-sm">{t`Ticket type`}<select className="desk-input" value={value} onChange={(e) => onChange(e.target.value)}><option value="">{t`Choose a ticket`}</option>{rows.data?.map((ticket) => <option key={ticket.id} value={ticket.id}>{ticketOptionText(ticket, chargesOn, currency)}</option>)}</select>{rows.error ? <span role="alert">{rows.error.message}</span> : null}</label>;
}

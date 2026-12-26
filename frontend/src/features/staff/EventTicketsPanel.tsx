import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../components/ui/NumberTextInput";
import { useState } from "react";
import { Card, StatusPill } from "../../components/ui";
import { ticketPrice, useEventTicketing, type StaffTicket } from "./eventTicketingApi";
import { EventPanelPager } from "./EventPanelPager";
import { eventErrorText } from "./eventUi";
import { panelEmpty, panelField, panelInput } from "./eventPanelStyles";
import { EventTicketRow } from "./EventTicketRow";
import { useStaffChargesOn } from "./useStaffChargesOn";
import { LogoLoader } from "../../components/LogoLoader";
import { EventTimeInput } from "../events/EventTimeInput";
import { NumberInput } from "../../components/ui/NumberInput";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { useUnsavedForm, useUnsavedWork } from "../../lib/unsavedWork";


export function EventTicketsPanel({ visible = true,  eventId, disabled = false, readOnly = false, currency }: { visible?: boolean;  eventId: number; disabled?: boolean;
  /** The event's charge currency, so prices go through the shared money formatter. */
  currency?: string;
  /** A21: registration staff read the ticket types; only event managers add or change them. */
  readOnly?: boolean }) {
  const [page, setPage] = useState(1);
  const { rows, create } = useEventTicketing<StaffTicket>(eventId, "ticket-types", page);
  useStepBackPage(rows, page, setPage);
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("0.00");
  const [audience, setAudience] = useState("public");
  const [capacity, setCapacity] = useState(0);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  // The name is emptied after a save; the other fields stay for the next ticket, so they count until they are sent.
  useUnsavedWork(name !== "");
  const sent = useUnsavedForm([amount, capacity, start, end]);
  const error = rows.error || create.error;
  const chargesOn = useStaffChargesOn("events"); // #184: free events take no ticket price
  if (!visible) return null;
  return <section className="grid gap-4" aria-label={t`Event ticket types`}>
    <div><h3 className="title-section">{t`Ticket types`}</h3>
      <p className="mt-1 text-sm text-muted">{t`Member tickets are available only while membership is enabled and the attendee is an active member.`}{chargesOn ? t` Quotes are fixed at registration.` : ""}</p>
      {chargesOn ? null : <p className="mt-1 text-sm text-muted">{t`Event charges are off in this space, so events are free.`}</p>}</div>
    {readOnly ? <p className="text-sm text-muted">{t`You can see the ticket types. Ask an event manager to add or change them.`}</p> : <Card><form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); create.mutate({ name, amount, audience, capacity, sales_start_at: start || null, sales_end_at: end || null }, { onSuccess: () => { sent(); setName(""); } }); }}>
      <label className={panelField}>{t`Ticket name`}<input className={panelInput} required maxLength={100} value={name} disabled={disabled} onChange={(e) => setName(e.target.value)} /></label>
      {chargesOn ? <label className={panelField}>{t`Price`}<NumberTextInput money currency={currency} className={panelInput} min="0" step="any" required value={amount} disabled={disabled} onChange={text => setAmount(text)} /></label> : null}
      <label className={panelField}>{t`Ticket audience`}<select className={panelInput} value={audience} disabled={disabled} onChange={(e) => setAudience(e.target.value)}><option value="public">{t`All accounts`}</option><option value="member">{t`Active members`}</option></select></label>
      <label className={panelField}>{t`Ticket capacity (0 = unlimited)`}<NumberInput className={panelInput} min="0" value={capacity} disabled={disabled} onChange={next => setCapacity(next)} /></label>
      <EventTimeInput label={t`Sales start`} value={start} disabled={disabled} onChange={iso => setStart(iso ?? "")} />
      <EventTimeInput label={t`Sales end`} value={end} disabled={disabled} onChange={iso => setEnd(iso ?? "")} />
      <button className="desk-button-primary justify-self-start" type="submit" disabled={disabled || create.isPending}>{t`Add ticket type`}</button>
    </form></Card>}
    {error ? <p role="alert" className="text-sm text-danger">{eventErrorText(error)}</p> : null}
    {rows.isLoading ? <LogoLoader label={t`Loading ticket types…`} size={48} className="min-h-16 py-3" /> : null}
    {rows.data?.results.length === 0 ? <p className={panelEmpty}>{t`No ticket types yet.`}</p> : null}
    {rows.data?.results.length ? <ul className="grid gap-3">{rows.data.results.map((row) => readOnly ? <ReadOnlyTicket key={row.id} row={row} showPrice={chargesOn} currency={currency} />
      : <EventTicketRow key={row.id} row={row} eventId={eventId} disabled={disabled} currency={currency} />)}</ul> : null}
    <EventPanelPager page={page} setPage={setPage} count={rows.data?.count} previous={rows.data?.previous} next={rows.data?.next} />
  </section>;
}

function ReadOnlyTicket({ row, showPrice, currency }: { row: StaffTicket; showPrice: boolean; currency?: string }) {
  const sold = row.registration_count ?? 0;
  return <li className="grid gap-1 rounded-lg border border-line bg-panel p-3 text-sm">
    <span className="flex flex-wrap items-center gap-2"><strong className="text-ink">{row.name}</strong>
      {row.is_active === false ? <StatusPill tone="neutral" label={t`Not on sale`} /> : null}</span>
    <span className="text-muted">{row.audience === "member" ? t`Active members` : t`All accounts`}
      {" · "}{row.capacity ? t`${sold} of ${ph({ capacity: row.capacity })} taken` : t`${sold} taken, no limit`}
      {showPrice ? <>{" · "}{t`Price ${ph({ ticketPrice: ticketPrice(row.amount, currency) })}`}</> : null}</span>
  </li>;
}

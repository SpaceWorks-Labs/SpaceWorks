import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../components/ui/NumberTextInput";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ActionControl, Card, ErrorBlock, StatusPill } from "../../components/ui";
import { formatMoney, minorToDecimal } from "../../lib/money";
import { eventOptions, useEventTicketing, type EventPromo, type StaffTicket, type TicketOrderFields } from "./eventTicketingApi";
import { useEvent } from "./eventsApi";
import { EventPanelPager } from "./EventPanelPager";
import { panelEmpty, panelField, panelInput, panelReveal, panelRow } from "./eventPanelStyles";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { EventTimeInput } from "../events/EventTimeInput";
import { NumberInput } from "../../components/ui/NumberInput";
import { useStepBackPage } from "../../lib/useStepBackPage";
import { useUnsavedForm } from "../../lib/unsavedWork";

type Promo = EventPromo & { kind?: "discount" | "access" };

export function EventPromosPanel({ visible = true, eventId, disabled = false }: { visible?: boolean; eventId: number; disabled?: boolean }) {
  const [page, setPage] = useState(1);
  const { rows, create, revoke } = useEventTicketing<Promo>(eventId, "promo-codes", page);
  useStepBackPage(rows, page, setPage);
  const { data: event } = useEvent(eventId);
  const currency = event?.currency ?? "";
  const step = minorToDecimal(1, currency);
  const ordersOn = event?.ticketing_features?.includes("events.orders") && !event.registration_requires_approval
    && (event.registration_audience === "members" || event.registration_audience === "accounts");
  const typesOn = Boolean(ordersOn && event?.ticketing_features?.includes("events.ticket_types"));
  const types = useQuery({ queryKey: ["event", eventId, "ticket-types", "all"], enabled: visible && typesOn, retry: false,
    queryFn: () => eventOptions<StaffTicket & Partial<TicketOrderFields>>(`/admin/events/${eventId}/ticket-types/`) });
  const [kind, setKind] = useState<"discount" | "access">("discount");
  const [mode, setMode] = useState("percent");
  const [amount, setAmount] = useState("");
  const [appliesPer, setAppliesPer] = useState("ticket");
  const [ticketType, setTicketType] = useState("");
  const [customCode, setCustomCode] = useState("");
  const [percent, setPercent] = useState(20);
  const [limit, setLimit] = useState(1);
  const [expiry, setExpiry] = useState("");
  const [code, setCode] = useState("");
  const sent = useUnsavedForm([kind, mode, amount, appliesPer, ticketType, customCode, percent, limit, expiry]);
  const error = rows.error || create.error || revoke.error;
  const access = kind === "access";
  const ticketTypes = (types.data ?? []).filter(row => row.is_active !== false && (!access || row.is_hidden));
  const selectedType = ticketTypes.find(row => String(row.id) === ticketType);
  const formDisabled = disabled || create.isPending;
  if (!visible) return null;
  return <section className="grid gap-4" aria-label={t`Event promo codes`}>
    <h3 className="title-section">{t`Promo codes`}</h3>
    <Card><form className="grid gap-4" onSubmit={e => {
      e.preventDefault();
      if (formDisabled || (access && (!typesOn || !selectedType))) return;
      const discount = mode === "percent" ? { percent_off: percent } : { amount_off: amount };
      create.mutate({
        ...(access ? { kind: "access" } : { ...discount, ...(ordersOn && appliesPer === "order" ? { applies_per: "order" } : {}) }),
        ...(typesOn && selectedType ? { ticket_type_id: selectedType.id } : {}),
        ...(customCode ? { code: customCode } : {}), max_uses: limit, expires_at: expiry || null,
      }, { onSuccess: row => { sent(); setCode(row.code ?? ""); } });
    }}>
      <fieldset className="grid gap-4" disabled={formDisabled}>
        {typesOn ? <label className={panelField}>{t`Code type`}<select className={panelInput} value={kind} onChange={e => {
          setKind(e.target.value === "access" ? "access" : "discount"); setTicketType("");
        }}><option value="discount">{t`Discount`}</option><option value="access">{t`Access code`}</option></select></label> : null}
        {!access ? <>
          <label className={panelField}>{t`Discount type`}<select className={panelInput} value={mode} onChange={e => setMode(e.target.value)}>
            <option value="percent">{t`Percentage`}</option><option value="amount">{t`Fixed amount`}</option>
          </select></label>
          {ordersOn ? <label className={panelField}>{t`Apply discount per`}<select className={panelInput} value={appliesPer} onChange={e => setAppliesPer(e.target.value)}>
            <option value="ticket">{t`Ticket`}</option><option value="order">{t`Order`}</option>
          </select></label> : null}
          {mode === "percent" ? <label className={panelField}>{t`Percent discount`}<NumberInput className={panelInput} required min="1" max="100"
            value={percent} onChange={next => setPercent(next)} /></label>
            : <label className={panelField}>{t`Amount discount`}<NumberTextInput money currency={currency} className={panelInput} required min={step} step={step}
              value={amount} onChange={text => setAmount(text)} /></label>}
        </> : null}
        {typesOn ? <label className={panelField}>{t`Ticket type`}<select className={panelInput} required={access} value={selectedType?.id ?? ""}
          disabled={types.isPending || Boolean(types.error)} onChange={e => setTicketType(e.target.value)}>
          <option value="">{access ? t`Choose a hidden ticket type` : t`Every ticket type`}</option>
          {ticketTypes.map(ticket => <option key={ticket.id} value={ticket.id}>{ticket.name}</option>)}
        </select></label> : null}
        {typesOn && types.isLoading ? <LiveStatus className="text-sm text-muted">{t`Loading ticket types…`}</LiveStatus> : null}
        {typesOn && types.error ? <ErrorBlock error={types.error} onRetry={() => { void types.refetch(); }} /> : null}
        {access && types.isSuccess && !ticketTypes.length ? <p className="text-sm text-muted">{t`Add a hidden ticket type before creating an access code.`}</p> : null}
        <label className={panelField}>{t`Code (optional)`}<input className={panelInput} minLength={8} maxLength={128} value={customCode} onChange={e => setCustomCode(e.target.value)} /></label>
        <label className={panelField}>{t`Maximum redemptions`}<NumberInput className={panelInput} required min="1" value={limit} onChange={next => setLimit(next)} /></label>
        <EventTimeInput label={t`Promo expiry`} value={expiry} onChange={iso => setExpiry(iso ?? "")} />
        <button className="desk-button-primary justify-self-start" type="submit" disabled={formDisabled || (access && !selectedType)}>{t`Create promo code`}</button>
      </fieldset>
    </form></Card>
    {code ? <LiveStatus as="div" className={panelReveal}><p>{t`Copy this code now. It is shown once.`}</p><output className="code-text break-all">{code}</output><button className="desk-button" type="button" onClick={() => setCode("")}>{t`Hide code`}</button></LiveStatus> : null}
    {error ? <p role="alert" className="text-sm text-danger">{error.message}</p> : null}
    {rows.isLoading ? <LogoLoader label={t`Loading promo codes…`} size={48} className="min-h-16 py-3" /> : null}
    {rows.data?.results.length === 0 ? <p className={panelEmpty}>{t`No promo codes yet.`}</p> : null}
    {rows.data?.results.length ? <ul className="grid gap-3">{rows.data.results.map((row) => <li key={row.id} className={panelRow}>
      <div className="min-w-0"><p className="title-section">{t`Promo ${ph({ id: row.id })}`}</p>
        <p className="mt-1 text-sm tabular-nums text-muted">{row.kind === "access" ? t`Access code · ${ph({ uses: row.uses })}/${ph({ maxUses: row.max_uses })} uses`
          : row.percent_off ? t`${ph({ percentOff: row.percent_off })}% discount · ${ph({ uses: row.uses })}/${ph({ maxUses: row.max_uses })} uses`
            : t`${ph({ amountOff: formatMoney(row.amount_off, currency) })} off · ${ph({ uses: row.uses })}/${ph({ maxUses: row.max_uses })} uses`}</p></div>
      {row.revoked_at ? <StatusPill label={t`Revoked`} /> : <ActionControl action={{ label: t`Revoke promo ${ph({ id: row.id })}`, tone: "danger", disabled: disabled || revoke.isPending, onClick: () => revoke.mutate(row.id),
        confirm: { title: t`Revoke promo ${ph({ id: row.id })}?`, message: t`The code stops working at once and cannot be turned back on. People who already registered with it keep their place.`, confirmLabel: t`Revoke` } }} />}
    </li>)}</ul> : null}
    <EventPanelPager page={page} setPage={setPage} count={rows.data?.count} previous={rows.data?.previous} next={rows.data?.next} />
  </section>;
}

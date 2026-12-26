import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { useRef, useState } from "react";
import { LogoLoader } from "../../../components/LogoLoader";
import { ErrorBlock, PagePager } from "../../../components/ui";
import { useUrlListState } from "../../../lib/useUrlListState";
import { useEventTicketing, useTicketTypeChanges, type StaffTicket, type TicketOrderFields as OrderFields } from "../eventTicketingApi";
import { panelField, panelInput, panelRow } from "../eventPanelStyles";
import { NumberInput } from "../../../components/ui/NumberInput";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { useUnsavedForm } from "../../../lib/unsavedWork";

type OrderTicket = StaffTicket & Partial<OrderFields>;

function OptionsRow({ ticket, eventId, disabled }: { ticket: OrderTicket; eventId: number; disabled: boolean }) {
  const { update } = useTicketTypeChanges(eventId);
  const submitting = useRef(false);
  const [values, setValues] = useState<OrderFields>({ tier_group: ticket.tier_group ?? "", tier_rank: ticket.tier_rank ?? 0,
    pricing_mode: ticket.pricing_mode ?? "fixed", min_amount: ticket.min_amount ?? "0.00", seats_per_ticket: ticket.seats_per_ticket ?? 1,
    is_hidden: ticket.is_hidden ?? false, min_quantity: ticket.min_quantity ?? 1, per_order_limit: ticket.per_order_limit ?? 0 });
  const sent = useUnsavedForm(values);
  const set = <K extends keyof OrderFields>(key: K, value: OrderFields[K]) => setValues(current => ({ ...current, [key]: value }));
  return <li className={`${panelRow} grid`}>
    <form className="grid w-full gap-3 sm:grid-cols-2" aria-label={t`Order options for ${ph({ ticketName: ticket.name })}`}
      onSubmit={event => {
        event.preventDefault();
        if (disabled || submitting.current) return;
        submitting.current = true;
        // The lowest amount counts only while buyers choose the price; hidden, the saved one is sent (review B-1).
        const patch = values.pricing_mode === "pwyw" ? values : { ...values, min_amount: ticket.min_amount ?? "0.00" };
        update.mutate({ id: ticket.id, patch }, { onSuccess: sent, onSettled: () => { submitting.current = false; } });
      }}>
      <p className="font-semibold text-ink sm:col-span-2">{ticket.name}</p>
      <label className={panelField}>{t`Tier group`}<input className={panelInput} value={values.tier_group} disabled={disabled} onChange={event => set("tier_group", event.target.value)} /></label>
      <label className={panelField}>{t`Tier order`}<NumberInput className={panelInput} min="0" value={values.tier_rank} disabled={disabled} onChange={next => set("tier_rank", next)} /></label>
      <label className={panelField}>{t`Pricing`}<select className={panelInput} value={values.pricing_mode} disabled={disabled}
        onChange={event => set("pricing_mode", event.target.value as OrderFields["pricing_mode"])}><option value="fixed">{t`Fixed price`}</option><option value="pwyw">{t`Pay what you want`}</option></select></label>
      {values.pricing_mode === "pwyw" ? <label className={panelField}>{t`Lowest amount`}<NumberTextInput money required className={panelInput} min="0" step="any" value={values.min_amount} disabled={disabled} onChange={text => set("min_amount", text)} /></label> : null}
      <label className={panelField}>{t`People per ticket`}<NumberInput className={panelInput} min="1" value={values.seats_per_ticket} disabled={disabled} onChange={next => set("seats_per_ticket", next)} /></label>
      <label className={panelField}>{t`Fewest per order`}<NumberInput className={panelInput} min="1" value={values.min_quantity} disabled={disabled} onChange={next => set("min_quantity", next)} /></label>
      <label className={panelField}>{t`Most per order (0 = no limit)`}<NumberInput className={panelInput} min="0" value={values.per_order_limit} disabled={disabled} onChange={next => set("per_order_limit", next)} /></label>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={values.is_hidden} disabled={disabled} onChange={event => set("is_hidden", event.target.checked)} />{t`Hidden: sold only with an access code`}</label>
      {update.error ? <p role="alert" className="text-sm text-danger sm:col-span-2">{update.error.message}</p> : null}
      <button className="desk-button justify-self-start" type="submit" disabled={disabled || update.isPending}>{t`Save options`}</button>
    </form>
  </li>;
}

/** G29: tiers, pay-what-you-want, group tickets, hidden tickets and quantity rules per ticket type. */
export function TicketOrderOptions({ eventId, disabled = false }: { eventId: number; disabled?: boolean }) {
  const { page, setPage, replacePage } = useUrlListState({ page: "1" }, "ticket-options-");
  const { rows } = useEventTicketing<OrderTicket>(eventId, "ticket-types", page);
  useStepBackPage(rows, page, replacePage);
  return <div className="grid gap-3">
    {rows.isLoading ? <LogoLoader label={t`Loading ticket types…`} size={48} className="min-h-16 py-3" />
      : rows.isError ? <ErrorBlock error={rows.error} resource={t`ticket types`} onRetry={() => { void rows.refetch(); }} />
      : rows.data?.results.length ? <ul className="grid gap-3" aria-label={t`Ticket order options`}>
        {rows.data.results.map(ticket => <OptionsRow key={ticket.id} ticket={ticket} eventId={eventId} disabled={disabled} />)}
      </ul> : <p className="text-sm text-muted">{page === 1 ? t`Add a ticket type first.` : t`No ticket types on this page.`}</p>}
    <PagePager page={page} setPage={setPage} count={rows.data?.count} disabled={rows.isFetching} />
  </div>;
}

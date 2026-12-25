import { t } from "@lingui/core/macro";
import { Repeat } from "lucide-react";
import { LogoLoader } from "../../../components/LogoLoader";
import { Card, ErrorBlock } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { panelField, panelInput } from "../eventPanelStyles";
import { useSalesSettings, type SalesSettings } from "./staffTicketingApi";
import { NumberInput } from "../../../components/ui/NumberInput";
import { changedOnly } from "../../../lib/keepTyped";
import { useServerDraft } from "../../../lib/useServerDraft";

/** Booking fee, order size and the transfer / type-change switches for one event. */
export function EventSalesRules({ eventId, transfers, disabled = false }: { eventId: number; transfers: boolean; disabled?: boolean }) {
  const { settings, save } = useSalesSettings(eventId);
  // Decision 2194: without the saved values there is no form, so defaults can never be saved over them.
  if (!settings.data) return <Card>{settings.error ? <ErrorBlock error={settings.error} onRetry={() => void settings.refetch()} /> : <LogoLoader label={t`Loading sales rules…`} size={48} className="min-h-24 py-3" />}</Card>;
  return <SalesRulesForm key={eventId} saved={settings.data} save={save} transfers={transfers} disabled={disabled} />;
}

function SalesRulesForm({ saved, save, transfers, disabled }: { saved: SalesSettings; save: ReturnType<typeof useSalesSettings>["save"]; transfers: boolean; disabled: boolean }) {
  const { value: values, loaded, set: setValues, saved: keepLater } = useServerDraft(saved);
  const set = <K extends keyof SalesSettings>(key: K, value: SalesSettings[K]) => setValues(current => ({ ...current, [key]: value }));
  return <Card><form className="grid gap-4" aria-label={t`Sales rules`} onSubmit={event => { event.preventDefault(); save.mutate(changedOnly(values, loaded), { onSuccess: () => { keepLater(values); toast(t`Sales rules saved.`); } }); }}>
    <h3 className="title-section">{t`Sales rules`}</h3>
    <label className={panelField}>{t`Booking fee, fixed per order`}<input className={panelInput} type="number" min="0" step="any" value={values.booking_fee_fixed} disabled={disabled}
        onChange={event => set("booking_fee_fixed", event.target.value)} /></label>
    <label className={panelField}>{t`Booking fee, percent of tickets`}<NumberInput className={panelInput} min="0" max="100" step="0.01" value={values.booking_fee_bps / 100} disabled={disabled}
        onChange={next => set("booking_fee_bps", Math.round(next * 100))} /></label>
    <label className={panelField}>{t`Most tickets in one order`}<NumberInput className={panelInput} min="1" value={values.max_tickets_per_order} disabled={disabled}
        onChange={next => set("max_tickets_per_order", next)} /></label>
    {transfers ? <fieldset className="grid gap-2">
      <legend className="flex items-center gap-2 text-sm font-semibold"><Repeat aria-hidden="true" size={16} />{t`Transfers`}</legend>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={values.transfers_allowed} disabled={disabled}
        onChange={event => set("transfers_allowed", event.target.checked)} />{t`Attendees may pass their ticket to someone else`}</label>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={values.type_changes_allowed} disabled={disabled}
        onChange={event => set("type_changes_allowed", event.target.checked)} />{t`Attendees may change ticket type`}</label>
      <label className={panelField}>{t`Stop transfers this many hours before the start`}<NumberInput className={panelInput} min="0" value={values.transfer_cutoff_hours} disabled={disabled}
          onChange={next => set("transfer_cutoff_hours", next)} /></label>
    </fieldset> : null}
    {save.error ? <p role="alert" className="text-sm text-danger">{save.error.message}</p> : null}
    <button className="desk-button-primary justify-self-start" type="submit" disabled={disabled || save.isPending}>{t`Save sales rules`}</button>
  </form></Card>;
}

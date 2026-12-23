import { ph, t } from "@lingui/core/macro";
import { ticketPrice } from "../eventTicketingApi";
import { useState } from "react";
import { ActionControl, Card } from "../../../components/ui";
import { panelEmpty, panelField, panelInput, panelRow } from "../eventPanelStyles";
import { useEventAddons } from "./staffTicketingApi";

/** G30: kit, lunch, T-shirts with sizes, session seats -- event-local stock, never hardware inventory. */
export function EventAddonsEditor({ eventId, disabled = false, currency }: { eventId: number; disabled?: boolean; currency?: string }) {
  const { rows, create, update, remove } = useEventAddons(eventId);
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("0.00");
  const [kind, setKind] = useState("other");
  const [stock, setStock] = useState(0);
  const [sizes, setSizes] = useState("");
  const error = rows.error || create.error || update.error || remove.error;
  const submit = () => create.mutate({ name, amount, kind, stock,
    variants: sizes.split(",").map(label => label.trim()).filter(Boolean).map(label => ({ label, stock: 0 })) },
    { onSuccess: () => { setName(""); setSizes(""); } });
  return <section className="grid gap-3" aria-label={t`Ticket add-ons`}>
    <h3 className="title-section">{t`Add-ons`}</h3>
    <Card><form className="grid gap-4" onSubmit={event => { event.preventDefault(); submit(); }}>
      <label className={panelField}>{t`Name`}<input className={panelInput} required maxLength={100} value={name} disabled={disabled} onChange={event => setName(event.target.value)} /></label>
      <label className={panelField}>{t`Kind`}<select className={panelInput} value={kind} disabled={disabled} onChange={event => setKind(event.target.value)}>
        <option value="kit">{t`Kit`}</option><option value="meal">{t`Meal`}</option><option value="merch">{t`Merchandise`}</option>
        <option value="session">{t`Session seat`}</option><option value="other">{t`Other`}</option></select></label>
      <label className={panelField}>{t`Price`}<input className={panelInput} type="number" min="0" step="any" value={amount} disabled={disabled} onChange={event => setAmount(event.target.value)} /></label>
      <label className={panelField}>{t`Stock (0 = unlimited)`}<input className={panelInput} type="number" min="0" value={stock} disabled={disabled} onChange={event => setStock(Number(event.target.value))} /></label>
      <label className={panelField}>{t`Sizes or options, comma separated (optional)`}<input className={panelInput} value={sizes} disabled={disabled} onChange={event => setSizes(event.target.value)} /></label>
      <button className="desk-button-primary justify-self-start" type="submit" disabled={disabled || create.isPending}>{t`Add add-on`}</button>
    </form></Card>
    {error ? <p role="alert" className="text-sm text-danger">{error.message}</p> : null}
    {rows.data?.results.length === 0 ? <p className={panelEmpty}>{t`No add-ons yet.`}</p> : null}
    <ul className="grid gap-3">{rows.data?.results.map(addon => <li key={addon.id} className={panelRow}>
      <span className="grid gap-0.5"><span className="font-semibold text-ink">{addon.is_active ? addon.name : t`${ph({ addonName: addon.name })} (not on sale)`}</span>
        <span className="text-sm text-muted">{addon.remaining != null ? t`${ph({ ticketPrice: ticketPrice(addon.amount, addon.currency ?? currency) })} · sold ${ph({ sold: addon.sold })} · ${ph({ addonRemaining: addon.remaining })} left`
          : t`${ph({ ticketPrice: ticketPrice(addon.amount, addon.currency ?? currency) })} · sold ${ph({ sold: addon.sold })}`}
          {addon.variants.length ? ` · ${addon.variants.map(variant => variant.label).join(", ")}` : ""}</span></span>
      <span className="flex gap-2">
        <button className="desk-button" type="button" disabled={disabled} onClick={() => update.mutate({ id: addon.id, patch: { is_active: !addon.is_active } })}>
          {addon.is_active ? t`Stop selling` : t`Sell again`}</button>
        {addon.sold === 0 ? <ActionControl action={{ label: t`Delete`, tone: "danger", disabled,
          confirm: { title: t`Delete ${ph({ addonName: addon.name })}?`, message: t`Nobody has bought it yet, so nothing else changes. This cannot be undone; add it again if you need it.`, confirmLabel: t`Delete add-on` },
          onClick: () => remove.mutate(addon.id) }} /> : null}
      </span>
    </li>)}</ul>
  </section>;
}

import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { ticketPrice } from "../eventTicketingApi";
import { useRef, useState } from "react";
import { ActionControl, Card, ErrorBlock } from "../../../components/ui";
import { panelEmpty, panelField, panelInput, panelRow } from "../eventPanelStyles";
import { useEventAddons, type StaffAddon } from "./staffTicketingApi";
import { NumberInput } from "../../../components/ui/NumberInput";
import { useUnsavedWork } from "../../../lib/unsavedWork";

/** G30: kit, lunch, T-shirts with sizes, session seats -- event-local stock, never hardware inventory. */
/** What the form holds before anyone types: a new add-on, or the one being edited. */
function fieldsOf(addon: StaffAddon | null) {
  const sold = addon?.variants.filter(variant => variant.is_active !== false) ?? [];
  return { name: addon?.name ?? "", amount: addon?.amount ?? "0.00", kind: addon?.kind ?? "other", stock: addon?.stock ?? 0,
    sizes: sold.map(variant => variant.label).join(", "), sizeStock: Object.fromEntries(sold.map(variant => [variant.label, variant.stock])) as Record<string, number> };
}

export function EventAddonsEditor({ eventId, disabled = false, currency }: { eventId: number; disabled?: boolean; currency?: string }) {
  const { rows, create, update, remove } = useEventAddons(eventId);
  const [editing, setEditing] = useState<StaffAddon | null>(null);
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("0.00");
  const [kind, setKind] = useState("other");
  const [stock, setStock] = useState(0);
  const [sizes, setSizes] = useState("");
  const [sizeStock, setSizeStock] = useState<Record<string, number>>({});
  const nameBox = useRef<HTMLInputElement>(null);
  const save = editing ? update : create;
  const error = create.error || update.error || remove.error;
  const labels = [...new Set(sizes.split(",").map(label => label.trim()).filter(Boolean))];
  const start = fieldsOf(editing);
  useUnsavedWork(JSON.stringify({ name, amount, kind, stock, sizes, sizeStock }) !== JSON.stringify(start));
  const fill = (addon: StaffAddon | null) => {
    const next = fieldsOf(addon);
    setEditing(addon); setName(next.name); setAmount(next.amount); setKind(next.kind); setStock(next.stock); setSizes(next.sizes); setSizeStock(next.sizeStock);
  };
  const submit = () => {
    const body = { name, amount, kind, stock, variants: labels.map(label => ({ label, stock: sizeStock[label] ?? 0 })) };
    if (editing) update.mutate({ id: editing.id, patch: body }, { onSuccess: () => fill(null) });
    else create.mutate(body, { onSuccess: () => fill(null) });
  };
  return <section className="grid gap-3" aria-label={t`Ticket add-ons`}>
    <h3 className="title-section">{t`Add-ons`}</h3>
    <Card><form className="grid gap-4" aria-label={editing ? t`Edit add-on` : t`New add-on`} onSubmit={event => { event.preventDefault(); submit(); }}>
      <label className={panelField}>{t`Name`}<input ref={nameBox} className={panelInput} required maxLength={100} value={name} disabled={disabled} onChange={event => setName(event.target.value)} /></label>
      <label className={panelField}>{t`Kind`}<select className={panelInput} value={kind} disabled={disabled} onChange={event => setKind(event.target.value)}>
        <option value="kit">{t`Kit`}</option><option value="meal">{t`Meal`}</option><option value="merch">{t`Merchandise`}</option>
        <option value="session">{t`Session seat`}</option><option value="other">{t`Other`}</option></select></label>
      <label className={panelField}>{currency ? t`Price (${ph({ currency })})` : t`Price`}<NumberTextInput money required currency={currency} className={panelInput} min="0" step="any" value={amount} disabled={disabled || Boolean(editing?.sold)} onChange={text => setAmount(text)} /></label>
      <label className={panelField}>{t`Stock (0 = unlimited)`}<NumberInput className={panelInput} min="0" value={stock} disabled={disabled} onChange={next => setStock(next)} /></label>
      <label className={panelField}>{t`Sizes or options, comma separated (optional)`}<input className={panelInput} value={sizes} disabled={disabled} onChange={event => setSizes(event.target.value)} /></label>
      {labels.map(size => <label key={size} className={panelField}>{t`Stock of ${ph({ size })} (0 = unlimited)`}<NumberInput className={panelInput} min="0" value={sizeStock[size] ?? 0} disabled={disabled}
        onChange={next => setSizeStock({ ...sizeStock, [size]: next })} /></label>)}
      {editing?.sold ? <p className="text-sm text-muted">{t`The price is fixed because people bought this add-on. Add a new one for another price.`}</p> : null}
      <div className="flex flex-wrap gap-2"><button className="desk-button-primary" type="submit" disabled={disabled || save.isPending}>{editing ? t`Save add-on` : t`Add add-on`}</button>
        {editing ? <button className="desk-button" type="button" onClick={() => { fill(null); update.reset(); }}>{t`Cancel`}</button> : null}</div>
    </form></Card>
    {error ? <p role="alert" className="text-sm text-danger">{error.message}</p> : null}
    <ErrorBlock error={rows.error} resource={t`Add-ons`} onRetry={() => void rows.refetch()} />
    {rows.data?.results.length === 0 ? <p className={panelEmpty}>{t`No add-ons yet.`}</p> : null}
    <ul className="grid gap-3">{rows.data?.results.map(addon => <li key={addon.id} className={panelRow}>
      <span className="grid gap-0.5"><span className="font-semibold text-ink">{addon.is_active ? addon.name : t`${ph({ addonName: addon.name })} (not on sale)`}</span>
        <span className="text-sm text-muted">{addon.remaining != null ? t`${ph({ ticketPrice: ticketPrice(addon.amount, addon.currency ?? currency) })} · sold ${ph({ sold: addon.sold })} · ${ph({ addonRemaining: addon.remaining })} left`
          : t`${ph({ ticketPrice: ticketPrice(addon.amount, addon.currency ?? currency) })} · sold ${ph({ sold: addon.sold })}`}
          {addon.variants.length ? ` · ${addon.variants.map(variant => variant.label).join(", ")}` : ""}</span></span>
      <span className="flex flex-wrap gap-2">
        <button className="desk-button" type="button" disabled={disabled} aria-label={t`Edit ${ph({ name: addon.name })}`} onClick={() => { fill(addon); update.reset(); nameBox.current?.focus(); }}>{t`Edit`}</button>
        <button className="desk-button" type="button" disabled={disabled} onClick={() => update.mutate({ id: addon.id, patch: { is_active: !addon.is_active } })}>
          {addon.is_active ? t`Stop selling` : t`Sell again`}</button>
        {addon.sold === 0 ? <ActionControl action={{ label: t`Delete`, tone: "danger", disabled,
          confirm: { title: t`Delete ${ph({ addonName: addon.name })}?`, message: t`Nobody has bought it yet, so nothing else changes. This cannot be undone; add it again if you need it.`, confirmLabel: t`Delete add-on` },
          onClick: () => remove.mutate(addon.id) }} /> : null}
      </span>
    </li>)}</ul>
  </section>;
}

import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { ticketPrice } from "../eventTicketingApi";
import { formatMoney } from "../../../lib/money";
import { useContext, useRef, useState } from "react";
import { QueryClientContext } from "@tanstack/react-query";
import { Repeat } from "lucide-react";
import { Callout, Card, ErrorBlock } from "../../../components/ui";
import { LogoLoader } from "../../../components/LogoLoader";
import { ScreenHelp } from "../../help/HelpLink";
import { capabilityOn } from "../../../lib/features";
import { panelEmpty, panelField, panelInput, panelRow } from "../eventPanelStyles";
import { usePassTypes, type PassType } from "./staffTicketingApi";
import { useStaffChargesOn } from "../useStaffChargesOn";
import { NumberInput } from "../../../components/ui/NumberInput";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type SpaceFlags = { id: number; enabled_modules?: string[]; enabled_features?: string[] };

/** Is a capability on in this makerspace? Read from the staff session's cached list, never fetched here
 * (and safely off where no query client is mounted). */
export function useStaffCapability(makerspaceId: number, key: string) {
  const client = useContext(QueryClientContext);
  const spaces = client?.getQueryData<SpaceFlags[]>(["staff", "makerspaces"]);
  const space = Array.isArray(spaces) ? spaces.find(row => row.id === makerspaceId) : undefined;
  return space ? capabilityOn(space, key) : false;
}

const blank: PassType = { name: "", amount: "0.00", capacity: 0, occurrence_refund_amount: "0.00", sales_end_at: null, is_active: true };

/** G31: one pass for every future occurrence. The per-occurrence amount is owed (staff approve) if one is cancelled. */
export function SeriesPassTypes({ seriesId, disabled = false, seriesPublic = true }: { seriesId: number; disabled?: boolean; seriesPublic?: boolean }) {
  const { rows, save } = usePassTypes(seriesId);
  const [draft, setDraft] = useState<PassType>(blank);
  const [opened, setOpened] = useState<PassType>(blank);
  const open = (pass: PassType) => { setDraft(pass); setOpened(pass); };
  useUnsavedWork(JSON.stringify(draft) !== JSON.stringify(opened));
  const nameBox = useRef<HTMLInputElement>(null);
  const set = <K extends keyof PassType>(key: K, value: PassType[K]) => setDraft(current => ({ ...current, [key]: value }));
  // #184: a series pass is only ever sold, so a free events domain has nothing to set up here.
  const chargesOn = useStaffChargesOn("events");
  if (!chargesOn) return <p className="text-sm text-muted">{t`Event charges are off in this space, so events are free.`}</p>;
  return <section className="grid gap-3" aria-label={t`Series passes`}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="title-section flex items-center gap-2"><Repeat aria-hidden="true" size={18} />{t`Series passes`}</h3>
      <ScreenHelp screen="events.series-passes" className="" /></div>
    {/* Persona F1: a pass covers public dates only, and members can only buy one for a public series. */}
    {!seriesPublic ? <Callout size="inline" tone="warn" lead={t`Passes cover public dates only.`} body={t`This series is not public, so members cannot buy a pass. Turn on Public occurrences in Settings to sell it.`} /> : null}
    <Card><form className="grid gap-4" aria-label={draft.id ? t`Edit pass` : t`New pass`} onSubmit={event => { event.preventDefault(); save.mutate(draft, { onSuccess: () => open(blank) }); }}>
      {draft.id && draft.sold ? <p className="text-sm text-muted">{t`The price is fixed because passes were sold. Add a new pass for another price.`}</p> : null}
      <label className={panelField}>{t`Name`}<input ref={nameBox} className={panelInput} required maxLength={100} value={draft.name} disabled={disabled} onChange={event => set("name", event.target.value)} /></label>
      <label className={panelField}>{t`Price`}<NumberTextInput money required className={panelInput} min="0" step="any" value={draft.amount} disabled={disabled || Boolean(draft.id && draft.sold)} onChange={text => set("amount", text)} /></label>
      <label className={panelField}>{t`Passes available (0 = unlimited)`}<NumberInput className={panelInput} min="0" value={draft.capacity} disabled={disabled} onChange={next => set("capacity", next)} /></label>
      <label className={panelField}>{t`Owed back per cancelled occurrence`}<NumberTextInput money required className={panelInput} min="0" step="any" value={draft.occurrence_refund_amount} disabled={disabled} onChange={text => set("occurrence_refund_amount", text)} /></label>
      {save.error ? <p role="alert" className="text-sm text-danger">{save.error.message}</p> : null}
      <div className="flex flex-wrap gap-2"><button className="desk-button-primary" type="submit" disabled={disabled || save.isPending}>{draft.id ? t`Save pass` : t`Add pass`}</button>
        {draft.id ? <button className="desk-button" type="button" onClick={() => { open(blank); save.reset(); }}>{t`Cancel`}</button> : null}</div>
    </form></Card>
    {rows.isLoading ? <LogoLoader label={t`Loading passes…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock error={rows.error} resource={t`Series passes`} onRetry={() => void rows.refetch()} />
    {rows.data?.results.length === 0 ? <p className={panelEmpty}>{t`No passes yet.`}</p> : null}
    <ul className="grid gap-3">{rows.data?.results.map(pass => <li key={pass.id} className={panelRow}>
      <span className="grid gap-0.5"><span className="font-semibold text-ink">{pass.is_active ? pass.name : t`${ph({ passName: pass.name })} (not on sale)`}</span>
        <span className="text-sm text-muted">{t`${ph({ ticketPrice: ticketPrice(pass.amount, pass.currency) })} · sold ${ph({ sold: pass.sold ?? 0 })} · ${ph({ refundAmount: pass.currency ? formatMoney(pass.occurrence_refund_amount, pass.currency) : pass.occurrence_refund_amount })} back per cancelled date`}</span></span>
      <span className="flex flex-wrap gap-2"><button className="desk-button" type="button" disabled={disabled} aria-label={t`Edit ${ph({ name: pass.name })}`}
        onClick={() => { open(pass); save.reset(); nameBox.current?.focus(); }}>{t`Edit`}</button>
        <button className="desk-button" type="button" disabled={disabled} onClick={() => save.mutate({ ...pass, is_active: !pass.is_active })}>
          {pass.is_active ? t`Stop selling` : t`Sell again`}</button></span>
    </li>)}</ul>
  </section>;
}

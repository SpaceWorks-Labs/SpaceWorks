import { ph, t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Card, EmptyState, ErrorBlock, Field } from "../../../components/ui";
import { amountProblem, typedAmount } from "../../../lib/decimalAmount";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, readTypedAmount, shownBoxText } from "../../../lib/typedNumber";
import { useSpaceCurrency } from "../../../lib/useSpaceCurrency";
import { currencyExponent, formatMoney } from "../../../lib/money";
import { fundraisingError, sponsorApi, sponsorKeys, type Tier } from "./staffSponsorsApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";

function TierPerks({ makerspaceId, tier, perks, canRecord, onEdit }: {
  makerspaceId: number; tier: Tier; canRecord: boolean; onEdit: () => void;
  /** Undefined until the list has loaded: an unknown list is not an empty one. */
  perks: { id: number; description: string; due_on: string | null }[] | undefined;
}) {
  const client = useQueryClient();
  const [description, setDescription] = useState("");
  useUnsavedWork(description !== "");
  const add = useMutation({ mutationFn: () => sponsorApi.createPerk(makerspaceId, { tier: tier.id, description, due_on: null }),
    onSuccess: () => { setDescription(""); void client.invalidateQueries({ queryKey: ["staff-sponsor-perks", makerspaceId] }); } });
  return <Card><div className="grid gap-3">
    <div className="flex flex-wrap items-baseline justify-between gap-2"><h3 className="title-section">{tier.name}</h3>
      {tier.amount ? <span className="text-sm tabular-nums text-muted">{formatMoney(tier.amount, tier.currency)}</span> : null}
      {canRecord ? <button type="button" className="desk-button" aria-label={t`Edit ${ph({ name: tier.name })}`} onClick={onEdit}>{t`Edit`}</button> : null}</div>
    {tier.description ? <p className="text-sm text-muted">{tier.description}</p> : null}
    {!perks ? null : perks.length ? <ul className="list-disc pl-5 text-sm">{perks.map(perk => <li key={perk.id}>{perk.description}</li>)}</ul>
      : <p className="text-sm text-muted">{t`No perks in this tier yet.`}</p>}
    {canRecord ? <form className="flex flex-wrap items-end gap-2" onSubmit={event => { event.preventDefault(); add.mutate(); }}>
      <label className="grid flex-1 gap-1 text-sm font-semibold text-ink">{t`Add a perk every ${ph({ tierName: tier.name })} sponsor gets`}<input className="desk-input" required maxLength={300} value={description} onChange={event => setDescription(event.target.value)} /></label>
      <button type="submit" className="desk-button" disabled={add.isPending}>{t`Add`}</button></form> : null}
    {add.error ? <p role="alert" className="text-sm text-danger">{fundraisingError(add.error)}</p> : null}
  </div></Card>;
}

/** The stored amount as this language types it: "1.500" dinars is "1,500" in German, which the reader knows (review B-2). */
const shownAmount = ({ amount, currency }: Tier) => amount && currency ? typedAmount(amount, currencyExponent(currency)) : amount ?? "";

/** Tiers group sponsors; a tier's perks are copied onto each of its sponsors as their own checklist. */
export function TiersEditor({ makerspaceId, canRecord }: { makerspaceId: number; canRecord: boolean }) {
  const client = useQueryClient();
  const tiers = useQuery({ queryKey: sponsorKeys.tiers(makerspaceId), queryFn: () => sponsorApi.tiers(makerspaceId) });
  const perks = useQuery({ queryKey: sponsorKeys.perks(makerspaceId, "all"), queryFn: () => sponsorApi.perks(makerspaceId, "all") });
  const [form, setForm] = useState({ name: "", rank: "0", amount: "", description: "" });
  const [editing, setEditing] = useState<number | null>(null);
  const nameBox = useRef<HTMLInputElement>(null);
  const clear = () => { setEditing(null); setForm({ name: "", rank: "0", amount: "", description: "" }); };
  // line-web-04b r6: both numbers are read by the shared reader. A tier's amount is optional; "1.000" is never guessed.
  const saved = tiers.data?.find(tier => tier.id === editing);
  const { currency: spaceCurrency } = useSpaceCurrency(makerspaceId, canRecord);
  const currency = saved?.amount ? saved.currency : spaceCurrency;
  const rank = parseIntegerDraft(form.rank, 0);
  const amount = readTypedAmount(form.amount, currency, saved?.amount);
  const amountBad = amount.state === "unreadable" || (amount.state === "number" && amount.value < 0);
  const create = useMutation({
    mutationFn: () => {
      const body = { name: form.name, rank: rank.value ?? Number.NaN, amount: amount.state === "number" ? amount.exact : null, description: form.description };
      return editing ? sponsorApi.updateTier(makerspaceId, editing, body) : sponsorApi.createTier(makerspaceId, body);
    },
    onSuccess: () => { clear();
      void client.invalidateQueries({ queryKey: sponsorKeys.tiers(makerspaceId) }); },
  });
  const templates = (tier: number) => perks.data?.filter(perk => perk.tier === tier && perk.sponsor === null);
  return <div className="grid gap-4">
    {tiers.isLoading ? <LiveStatus className="text-sm text-muted">{t`Loading tiers…`}</LiveStatus> : null}
    <ErrorBlock error={tiers.error} resource={t`Sponsor tiers`} onRetry={() => void tiers.refetch()} />
    <ErrorBlock error={perks.error} resource={t`Sponsor perks`} onRetry={() => void perks.refetch()} />
    {tiers.data && !tiers.data.length ? <EmptyState message={t`No tiers yet. Tiers are optional.`} /> : null}
    {tiers.data?.map(tier => <TierPerks key={tier.id} makerspaceId={makerspaceId} tier={tier} perks={templates(tier.id)}
      canRecord={canRecord} onEdit={() => { create.reset(); setEditing(tier.id); setForm({ name: tier.name, rank: String(tier.rank), amount: shownAmount(tier), description: tier.description });
        nameBox.current?.focus(); }} />)}
    {canRecord ? <form className="grid gap-3 sm:grid-cols-[2fr_1fr_1fr] sm:items-end" aria-label={editing ? t`Edit tier` : t`New tier`}
      onSubmit={event => { event.preventDefault(); if (rank.value !== null && !amountBad) create.mutate(); }}>
      <label className="grid gap-1 text-sm font-semibold text-ink">{editing ? t`Tier name` : t`New tier`}<input ref={nameBox} className="desk-input" required maxLength={80}
        value={form.name} onChange={event => setForm({ ...form, name: event.target.value })} /></label>
      <Field label={t`Order`} error={rank.error ?? undefined}><input className="desk-input" type="number" min="0" required
        value={shownBoxText(form.rank)} onChange={event => setForm({ ...form, rank: boxText(event.target) })} /></Field>
      <Field label={t`Suggested amount`} error={amountBad ? amountProblem(currency) : undefined}><input className="desk-input" inputMode="decimal"
        value={form.amount} onChange={event => setForm({ ...form, amount: event.target.value })} /></Field>
      <label className="grid gap-1 text-sm font-semibold text-ink sm:col-span-3">{t`Description (optional)`}<textarea className="desk-input" rows={2} maxLength={300}
        value={form.description} onChange={event => setForm({ ...form, description: event.target.value })} /></label>
      <div className="flex flex-wrap gap-2 sm:col-span-3"><button type="submit" className="desk-button" disabled={create.isPending || rank.value === null || amountBad}>{editing ? t`Save tier` : create.isPending ? t`Adding…` : t`Add tier`}</button>
        {editing ? <button type="button" className="desk-button" onClick={() => { clear(); create.reset(); }}>{t`Cancel`}</button> : null}</div>
    </form> : null}
    {create.error ? <p role="alert" className="text-sm text-danger">{fundraisingError(create.error)}</p> : null}
  </div>;
}

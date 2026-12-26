import { ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, EmptyState, ErrorText, Field, Modal, SettingsSection, StatusPill } from "../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { currencyExponent, formatPrice } from "../../../lib/money";
import { amountProblem, typedAmount } from "../../../lib/decimalAmount";
import { readTypedAmount, readTypedNumber } from "../../../lib/typedNumber";
import { useSpaceCurrency } from "../../../lib/useSpaceCurrency";
import { guestErrorText, guestKeys, guestStaffApi, type DayPassProduct, type Entitlements } from "../api";
import { BORROW_MODES, MACHINE_MODES, borrowModeLabel, entitlementSummary, machineModeLabel } from "../labels";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";

type Draft = { name: string; amount: string; currency: string; daily_cap: string; is_public: boolean; is_active: boolean; entitlements: Entitlements };
const blank = (currency: string): Draft => ({ name: "", amount: "0", currency, daily_cap: "", is_public: true, is_active: true, entitlements: {} });
/** The stored price as this language types it in the pass's currency (r5 F3), or as stored while that is unknown. */
const shownPrice = (row: DayPassProduct, spaceCurrency?: string) => {
  const currency = row.currency || spaceCurrency;
  return currency ? typedAmount(row.amount, currencyExponent(currency)) : row.amount; // Edit waits for a blank one's currency
};
const toDraft = (row: DayPassProduct, spaceCurrency?: string): Draft => ({ name: row.name, amount: shownPrice(row, spaceCurrency), currency: row.currency,
  daily_cap: row.daily_cap === null ? "" : String(row.daily_cap), is_public: row.is_public, is_active: row.is_active, entitlements: row.entitlements ?? {} });

/** Settings › Guest passes: the day passes a guest can buy or staff can sell (223 b). */
export function DayPassProductsSettings({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const key = guestKeys.products(makerspaceId);
  const products = useQuery({ queryKey: key, queryFn: () => guestStaffApi.products(makerspaceId) });
  // Asked only once the passes load, so a refused list makes no second request.
  const { currency: spaceCurrency, profile } = useSpaceCurrency(makerspaceId, products.isSuccess);
  const [archiving, setArchiving] = useState<DayPassProduct | null>(null);
  const [editing, setEditing] = useState<{ id: number | null; draft: Draft } | null>(null);
  const done = () => { void client.invalidateQueries({ queryKey: guestKeys.all(makerspaceId) }); };
  const save = useMutation({
    mutationFn: ({ id, draft }: { id: number | null; draft: Draft }) => {
      // r4 F1: the editor only saves a checked amount and cap, so nothing here turns typed text into a number.
      const cap = readTypedNumber(draft.daily_cap);
      const body = { ...draft, daily_cap: cap.state === "number" ? cap.value : null };
      return id === null ? guestStaffApi.createProduct(makerspaceId, body) : guestStaffApi.updateProduct(makerspaceId, id, body);
    },
    onSuccess: () => { setEditing(null); done(); },
  });
  const archive = useMutation({ mutationFn: (id: number) => guestStaffApi.archiveProduct(makerspaceId, id),
    onSuccess: () => { setArchiving(null); done(); } });
  const rows = products.isError ? [] : products.data ?? [];
  return <SettingsSection title={t`Day passes`} description={t`A priced pass records the amount owed under membership charges and can be paid online when online payments are on. A day pass gives no credit toward joining.`}>
    {products.isLoading ? <LogoLoader label={t`Loading day passes…`} size={48} className="min-h-16 py-3" /> : null}
    {products.isError ? <ErrorText message={guestErrorText(products.error)}
      onRetry={isRetryable(products.error) ? () => void products.refetch() : undefined} /> : null}
    {products.isSuccess && !rows.length ? <EmptyState message={t`No day passes yet.`} /> : null}
    <ul className="grid gap-3 py-3">
      {rows.map((row) => <li key={row.id} className="flex flex-wrap items-start gap-3 rounded-2xl border border-line p-4">
        <div className="min-w-0 flex-1 basis-56">
          <p className="title-section break-words">{row.name}</p>
          <p className="text-sm text-muted">{formatPrice(row.amount, row.currency)}{row.daily_cap ? ` · ${t`${ph({ dailyCap: row.daily_cap })} per day`}` : ""} · {entitlementSummary(row.entitlements)}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {row.archived_at ? <StatusPill label={t`Archived`} /> : <>
            <StatusPill tone={row.is_active ? "success" : "neutral"} label={row.is_active ? t`On sale` : t`Paused`} />
            {row.is_public ? <StatusPill label={t`Shown publicly`} /> : null}
            <button type="button" className="desk-button min-h-11" disabled={!row.currency && !spaceCurrency && !profile.isError}
              onClick={() => { save.reset(); setEditing({ id: row.id, draft: toDraft(row, spaceCurrency) }); }}>{t`Edit`}</button>
            <button type="button" className="desk-button-ghost min-h-11" disabled={archive.isPending} onClick={() => { archive.reset(); setArchiving(row); }}>{t`Archive`}</button>
          </>}
        </div>
      </li>)}
    </ul>
    {archiving && products.isSuccess ? <ConfirmDialog open tone="danger" title={archiving.name} confirmLabel={archive.error && isRetryable(archive.error) ? t`Retry` : t`Archive`}
      message={t`The day pass will go off sale. Existing passes stay on record, and you cannot put this product back on sale.`}
      pending={archive.isPending} error={archive.error} onCancel={() => setArchiving(null)} onConfirm={() => archive.mutate(archiving.id)} /> : null}
    {products.isSuccess ? <button type="button" className="desk-button min-h-11" onClick={() => { save.reset(); setEditing({ id: null, draft: blank("") }); }}>{t`Add a day pass`}</button> : null}
    {editing && !products.isError ? <DayPassEditor editing={editing} pending={save.isPending} error={save.error}
      stored={rows.find(row => row.id === editing.id)} spaceCurrency={spaceCurrency}
      onChange={(draft) => setEditing({ ...editing, draft })} onClose={() => setEditing(null)}
      onSave={(amount) => save.mutate({ ...editing, draft: { ...editing.draft, amount } })} /> : null}
  </SettingsSection>;
}

function DayPassEditor({ editing, pending, error, stored, spaceCurrency, onChange, onClose, onSave }: {
  editing: { id: number | null; draft: Draft }; pending: boolean; error: unknown; stored?: DayPassProduct; spaceCurrency?: string;
  onChange: (draft: Draft) => void; onClose: () => void; onSave: (amount: string) => void;
}) {
  const { draft } = editing;
  // r4 F1 (decision 2326): the price keeps its typed text and is read in the pass's currency; "12,50" is 12.50,
  // an emptied price is refused (a free pass is a typed 0), and a cap that is not a whole number is refused.
  // r5 F4: a blank currency is the space's own, never the first pass's or the dollar. The untouched price is the stored
  // one only while the currency is the one it was stored in: 12.50 dollars is not 12.50 yen. Until the space's currency
  // is known only a whole amount is read, which means the same in every currency.
  const currency = draft.currency.trim() || spaceCurrency;
  const storedCurrency = stored ? stored.currency || spaceCurrency : undefined;
  const keep = stored && currency && storedCurrency?.toUpperCase() === currency.toUpperCase() ? stored.amount : null;
  const read = currency ? readTypedAmount(draft.amount, currency, keep) : readTypedNumber(draft.amount);
  const amount = read.state === "number" && read.value >= 0 ? read.exact : null;
  const priceProblem = !draft.amount.trim() ? t`Enter a price. Use 0 for a free pass.` : amount !== null ? undefined
    : currency ? amountProblem(currency) : t`Enter a whole amount, or the currency, until the space's currency has loaded.`;
  const cap = readTypedNumber(draft.daily_cap);
  const capProblem = cap.state === "unreadable" || (cap.state === "number" && cap.value < 1) ? t`Enter a whole number of 1 or more, or leave it blank.` : undefined;
  const ready = !pending && Boolean(draft.name.trim()) && amount !== null && !priceProblem && !capProblem;
  const submit = () => { if (ready && amount !== null) onSave(amount); };
  const formId = useId();
  const errors = placeFieldErrors(error, ["name", "amount", "currency", "daily_cap"], error ? guestErrorText(error) : "");
  const set = <K extends keyof Draft>(field: K, value: Draft[K]) => onChange({ ...draft, [field]: value });
  const narrow = (field: keyof Entitlements, value: string) => {
    const next = { ...draft.entitlements };
    if (value) next[field] = value as never; else delete next[field];
    set("entitlements", next);
  };
  return <Modal open title={editing.id === null ? t`Add a day pass` : t`Edit day pass`} onClose={() => { if (!pending) onClose(); }}
    footer={<div className="flex flex-wrap justify-end gap-2">
      <button type="button" className="desk-button" disabled={pending} onClick={onClose}>{t`Cancel`}</button>
      <button type="submit" form={formId} className="desk-button-primary" disabled={!ready}>{pending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save day pass`}</button>
    </div>}>
    <form id={formId} className="grid gap-4" onSubmit={event => { event.preventDefault(); submit(); }}>
      <Field label={t`Name`} error={errors.on("name")}><input className="desk-input" maxLength={120} value={draft.name} onChange={(event) => set("name", event.target.value)} /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t`Price`} error={priceProblem ?? errors.on("amount")} hint={t`0 for a free pass.`}><input className="desk-input" inputMode="decimal" value={draft.amount} onChange={(event) => set("amount", event.target.value)} /></Field>
        <Field label={t`Currency`} error={errors.on("currency")} hint={t`Blank uses the space's currency.`}><input className="desk-input uppercase" maxLength={3} value={draft.currency} onChange={(event) => set("currency", event.target.value.toUpperCase())} /></Field>
      </div>
      <Field label={t`Passes per day`} error={capProblem ?? errors.on("daily_cap")} hint={t`Blank for no limit beyond the space's daily cap.`}>
        <input className="desk-input" inputMode="numeric" value={draft.daily_cap} onChange={(event) => set("daily_cap", event.target.value)} /></Field>
      <Field label={t`Borrowing on this pass`} hint={t`A pass can only narrow the space's guest rules, never widen them.`}>
        <select className="desk-input" value={draft.entitlements.borrow ?? ""} onChange={(event) => narrow("borrow", event.target.value)}>
          <option value="">{t`Same as the guest rules`}</option>{BORROW_MODES.map((mode) => <option key={mode} value={mode}>{borrowModeLabel(mode)}</option>)}</select></Field>
      <Field label={t`Machine use on this pass`}>
        <select className="desk-input" value={draft.entitlements.machines ?? ""} onChange={(event) => narrow("machines", event.target.value)}>
          <option value="">{t`Same as the guest rules`}</option>{MACHINE_MODES.map((mode) => <option key={mode} value={mode}>{machineModeLabel(mode)}</option>)}</select></Field>
      <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={draft.is_active} onChange={(event) => set("is_active", event.target.checked)} />{t`On sale`}</label>
      <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" className="h-5 w-5 accent-accent" checked={draft.is_public} onChange={(event) => set("is_public", event.target.checked)} />{t`Show on the public page and in the member area`}</label>
      {errors.general ? <ErrorText message={errors.general}
        onRetry={error && isRetryable(error) && ready ? submit : undefined} /> : null}
    </form>
  </Modal>;
}

import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Card, Field } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { financeError } from "../../finance/financeApi";
import { donationStaffApi, donationStaffKeys, type DonationSettings } from "./staffDonationsApi";
import { TaxExemptionsEditor } from "./TaxExemptionsEditor";
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { changedOnly } from "../../../lib/keepTyped";
import { useServerDraft } from "../../../lib/useServerDraft";
import { AmountListField, amountList, amountListProblem, typedAmountOrNull } from "./AmountListField";
import { typedAmount } from "../../../lib/decimalAmount";
import { currencyExponent } from "../../../lib/money";
import { useSpaceCurrency } from "../../../lib/useSpaceCurrency";

function settingsError(error: unknown) {
  if (error instanceof StructuredApiError && error.status === 403 && error.code === "setting_not_delegated") {
    return t`Only the Space Manager changes donation settings and the non-profit profile.`;
  }
  return financeError(error);
}

/**
 * The donation page's text and amounts, and the non-profit profile (decision 242(m)): Space Manager only.
 * On, tax receipts can be issued under a valid registration and the public pages show a Donate link;
 * off, gifts still work and every receipt says it is not a tax receipt.
 */
export function DonationSettingsForm({ makerspaceId, taxOn, canEdit = true }: {
  makerspaceId: number; taxOn: boolean; canEdit?: boolean;
}) {
  const client = useQueryClient();
  const settings = useQuery({ queryKey: donationStaffKeys.settings(makerspaceId), queryFn: () => donationStaffApi.settings(makerspaceId) });
  // r5 F2, F3: amounts are read in the space's currency, and stored ones are shown as this language types them
  // ("1,000" dinars in German), so a box nobody touched is the stored amount and never an error nobody caused.
  const { currency } = useSpaceCurrency(makerspaceId, canEdit);
  const shownAmount = (stored: string) => currency ? typedAmount(stored, currencyExponent(currency)) : stored;
  const toForm = (data: DonationSettings) => ({ ...data, minimum_amount: shownAmount(data.minimum_amount), tax_exemptions: data.tax_exemptions ?? [] });
  const { value: form, loaded, set: setForm, saved: savedForm, edited: formEdited } = useServerDraft<DonationSettings | null>(settings.data ? toForm(settings.data) : null);
  // One box per amount, so "10,50" is one amount, never 10 and 50; the minimum is read the same way (decision 2326).
  const { value: amounts, set: setAmounts, saved: savedAmounts, edited: amountsEdited } = useServerDraft<string[]>((settings.data?.suggested_amounts ?? []).map(shownAmount));
  const server = settings.data;
  const suggested = amountList(amounts, currency, server?.suggested_amounts);
  const minimum = form ? typedAmountOrNull(form.minimum_amount, currency, server ? [server.minimum_amount] : []) : null;
  const save = useMutation({
    mutationFn: () => donationStaffApi.saveSettings(makerspaceId, changedOnly(
      { ...form!, minimum_amount: minimum ?? form!.minimum_amount, suggested_amounts: suggested ?? [] }, { ...loaded!, minimum_amount: server!.minimum_amount, suggested_amounts: server!.suggested_amounts })),
    onMutate: () => ({ form, amounts }),
    onSuccess: (data, _sent, sent) => { client.setQueryData(donationStaffKeys.settings(makerspaceId), data); savedForm(sent.form, toForm(data)); savedAmounts(sent.amounts); },
  });
  if (!form) return settings.error ? <p role="alert" className="text-sm text-danger">{financeError(settings.error)}</p>
    : <LogoLoader label={t`Loading settings…`} size={48} className="min-h-16 py-3" />;
  const set = (patch: Partial<DonationSettings>) => setForm({ ...form, ...patch });
  const india = form.tax_exemptions.some(row => row.scheme === "in_80g");
  return <Card><form className="grid gap-4" aria-label={t`Donation settings`} onSubmit={event => { event.preventDefault(); if (suggested && minimum !== null) save.mutate(); }}>
    {!canEdit ? <p className="text-sm text-muted">{t`Only the Space Manager changes these settings.`}</p> : null}
    <fieldset disabled={!canEdit} className="grid min-w-0 gap-4">
      <Field label={t`Page introduction`}><textarea className="desk-input" rows={3} maxLength={500} value={form.page_intro}
        onChange={event => set({ page_intro: event.target.value })} /></Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <AmountListField label={t`Suggested amounts`} hint={t`Up to 8, one amount in each box.`} boxes={amounts} currency={currency}
          stored={server?.suggested_amounts ?? []} onChange={setAmounts} />
        <Field label={t`Smallest gift`} error={form.minimum_amount.trim() && minimum === null ? amountListProblem(currency) : undefined}><input className="desk-input tabular-nums" inputMode="decimal" required value={form.minimum_amount}
          onChange={event => set({ minimum_amount: event.target.value })} /></Field>
      </div>
      <fieldset className="grid gap-3">
        <legend className="title-section">{t`Non-profit profile`}</legend>
        <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={form.is_nonprofit}
          onChange={event => set({ is_nonprofit: event.target.checked })} />{t`This makerspace is a non-profit`}</label>
        <p className="text-sm text-muted">{form.is_nonprofit
          ? t`Your public pages show a Donate link, and givers can ask for a tax receipt while a registration below is valid.`
          : t`Gifts still work, but no tax receipts are issued and every receipt says it is not a tax receipt.`}</p>
        {form.is_nonprofit ? <>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t`Legal name`} hint={t`Printed at the top of every receipt.`}><input className="desk-input" maxLength={200}
              value={form.legal_name} onChange={event => set({ legal_name: event.target.value })} /></Field>
            <Field label={t`Registration number`} hint={t`Your trust, society, charity or company number.`}><input className="desk-input"
              maxLength={64} value={form.organization_registration_number}
              onChange={event => set({ organization_registration_number: event.target.value })} /></Field>
          </div>
          {taxOn ? <TaxExemptionsEditor rows={form.tax_exemptions} onChange={rows => set({ tax_exemptions: rows })} />
            : <p className="text-sm text-muted">{t`Turn on "Tax-exempt donation receipts" under Features to add tax-exemption registrations.`}</p>}
          {taxOn && india ? <Field label={t`Institution's PAN`} hint={t`Printed on 80G receipts.`}><input className="desk-input uppercase"
            maxLength={10} value={form.tax_exempt_registrant_pan}
            onChange={event => set({ tax_exempt_registrant_pan: event.target.value })} /></Field> : null}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t`Receipt signed by`}><input className="desk-input" maxLength={120} value={form.signatory_name}
              onChange={event => set({ signatory_name: event.target.value })} /></Field>
            <Field label={t`Their title`}><input className="desk-input" maxLength={120} value={form.signatory_title}
              onChange={event => set({ signatory_title: event.target.value })} /></Field>
          </div>
          <Field label={t`Receipt footer`} hint={t`A line printed at the bottom of every tax receipt.`}><textarea className="desk-input"
            rows={2} maxLength={500} value={form.receipt_footer} onChange={event => set({ receipt_footer: event.target.value })} /></Field>
        </> : null}
      </fieldset>
      {save.error ? <p role="alert" className="text-sm text-danger">{settingsError(save.error)}</p> : null}
      {save.isSuccess && !formEdited && !amountsEdited ? <LiveStatus className="text-sm text-muted">{t`Saved.`}</LiveStatus> : null}
      {canEdit ? <button type="submit" className="desk-button justify-self-start" disabled={save.isPending || !suggested || minimum === null}>{t`Save settings`}</button> : null}
    </fieldset>
  </form></Card>;
}

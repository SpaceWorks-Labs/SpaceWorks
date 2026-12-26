import { t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Receipt } from "lucide-react";

import { ErrorBlock, Field, SettingsRow } from "../../components/ui";
import { downloadStaffFile, staffRequest } from "../../lib/api";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { formatPercent, knownZone, localDateIn } from "../../lib/format";
import { formatMoney } from "../staff/paymentsApi";
import { StaffListContext } from "../staff/StaffListContext";
import { financeError } from "./financeApi";
import { GstinCheck } from "./GstinCheck";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { groupedChanges } from "../../lib/groupedChanges";
import { ChangedElsewhereNote } from "../../components/ui/ChangedElsewhereNote";
import { useServerDraft } from "../../lib/useServerDraft";

type Tax = {
  enabled: boolean; mode: "none" | "single" | "gst_india"; tax_name: string; rate_bps: number; prices_include_tax: boolean;
  gstin: string; state_code: string; scheme: "regular" | "composition"; exempt: boolean; sac_code: string;
  foreign_currency: "no_gst" | "export_lut"; lut_number: string; invoice_prefix: string; credit_note_prefix: string;
};
type Preview = { title: string; currency: string; taxable: string; tax: string; gross: string; supply_type: string;
  components: { code: string; label: string; rate_bps: number; amount: string }[]; notes: string[]; sample_number: string };

// Each preview line one message with named parts and a locale percent, not " @ x%:" glued in English (line-web-02-r2 F7, P6-F10).
function sampleText({ title, sample_number: number }: Preview) {
  return t`Sample: ${title} ${number}`;
}
function taxableText({ taxable, currency }: Preview) {
  const value = formatMoney(taxable, currency);
  return t`Taxable value ${value}`;
}
function componentText({ label, rate_bps, amount }: Preview["components"][number], currency: string) {
  const rate = formatPercent(rate_bps / 10_000, { maximumFractionDigits: 2 });
  const value = formatMoney(amount, currency);
  return t`${label} @ ${rate}: ${value}`;
}
function totalText({ gross, currency }: Preview) {
  const value = formatMoney(gross, currency);
  return t`Total ${value}`;
}
type Editable = Omit<Tax, "enabled">;
type Form = Editable & { rate: string };
const toForm = ({ enabled: _enabled, ...rest }: Tax): Form => ({ ...rest, rate: String(rest.rate_bps / 100) });
const withoutRate = ({ rate: _rate, ...rest }: Form): Editable => rest;

/** The fields that decide one thing together (screens-04-r4 F1): what tax is added, who charges it, and how foreign charges are treated. */
const RULES = [["mode", "tax_name", "rate_bps", "prices_include_tax", "scheme", "exempt"], ["gstin", "state_code"], ["foreign_currency", "lut_number"]] as const;
const DRAFT_RULES = [[...RULES[0], "rate"], RULES[1], RULES[2]] as const;

const modes = () => [["none", t`No tax`], ["single", t`One named tax (VAT, sales tax)`], ["gst_india", t`India GST`]] as const;

/** Tax policy (`billing.tax`): mode picker, live sample invoice and the GSTR-1 download. Space Manager only. */
export function TaxSettings({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const path = `/admin/makerspace/${makerspaceId}/billing/tax`;
  const policy = useQuery({ queryKey: ["billing-tax", makerspaceId], queryFn: () => staffRequest<Tax>(path) });
  const { value: form, loaded, set: setForm, saved, edited, changedElsewhere } = useServerDraft<Form | null>(policy.data ? toForm(policy.data) : null, DRAFT_RULES);
  const draft = form && withoutRate(form);
  const rate = form?.rate ?? "";
  const [rateTouched, setRateTouched] = useState(false);
  // The return's month is the space's month (space-clock-r6 F2).
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [month, setMonth] = useState(() => localDateIn(spaceZone).slice(0, 7));
  const validRate = /^\d{1,3}(?:[.,]\d{1,2})?$/.test(rate.trim()) && Number(rate.trim().replace(",", ".")) <= 100;
  const settings = draft?.mode === "none" ? draft
    : draft && validRate ? { ...draft, rate_bps: Math.round(Number(rate.trim().replace(",", ".")) * 100) } : null;
  const previewBody = settings ? JSON.stringify({ amount: "1000", settings }) : "";
  const debouncedPreview = useDebouncedValue(previewBody, 400);
  const preview = useQuery({
    queryKey: ["billing-tax-preview", makerspaceId, debouncedPreview], enabled: Boolean(debouncedPreview && previewBody === debouncedPreview && policy.data?.enabled),
    queryFn: ({ signal }) => staffRequest<Preview>(`${path}/preview`, { method: "POST", body: debouncedPreview, signal }),
    retry: false,
  });
  const download = useMutation({ mutationFn: (value: string) => downloadStaffFile(`${path}/gstr1.json?month=${encodeURIComponent(value)}`, `GSTR1-${value}.json`) });
  const validMonth = /^\d{4}-(?:0[1-9]|1[0-2])$/.test(month);
  const save = useMutation({
    mutationFn: async () => staffRequest<Tax>(path, { method: "PUT",
      body: JSON.stringify(settings && loaded ? await groupedChanges(settings, withoutRate(loaded), RULES,
        async () => withoutRate(toForm((await policy.refetch({ throwOnError: true })).data!))) : settings) }),
    onMutate: () => form,
    onSuccess: (data, _sent, sent) => { client.setQueryData(["billing-tax", makerspaceId], data); saved(sent, toForm(data)); setRateTouched(false); },
  });
  if (policy.error) return <ErrorBlock error={policy.error} onRetry={() => { void policy.refetch(); }} />;
  if (!policy.data || !draft) return <LiveStatus className="text-sm text-muted">{t`Loading tax settings…`}</LiveStatus>;
  if (!policy.data.enabled) {
    return <SettingsRow label={t`Tax`} helper={t`Turn on “Tax on charges” under Features to charge VAT or India GST. Until then no tax is charged and documents stay exactly as they are.`} >{null}</SettingsRow>;
  }
  const set = (patch: Partial<Form>) => setForm(current => current && { ...current, ...patch });
  const gst = draft.mode === "gst_india";
  return <SettingsRow label={t`Tax`} helper={t`Applies to charges raised from now on. Existing charges and issued documents never change.`}>
    <form className="grid min-w-0 gap-3" onSubmit={event => { event.preventDefault(); setRateTouched(true); if (settings) save.mutate(); }}>
      <fieldset className="grid gap-2"><legend className="text-sm font-semibold">{t`How you charge tax`}</legend>
        {modes().map(([value, label]) => <label key={value} className="flex min-h-11 items-center gap-2">
          <input type="radio" name="tax-mode" checked={draft.mode === value} onChange={() => set({ mode: value })} />{label}</label>)}
      </fieldset>
      {draft.mode !== "none" ? <div className="grid gap-3 sm:grid-cols-2">
        {draft.mode === "single" ? <Field label={t`Tax name`}><input className="desk-input" maxLength={32} value={draft.tax_name} onChange={event => set({ tax_name: event.target.value })} /></Field> : null}
        <Field label={t`Rate (%)`} error={rateTouched && !validRate ? t`Enter a rate from 0 to 100 with up to two decimal places.` : undefined}>
          <input className="desk-input" inputMode="decimal" value={rate} onBlur={() => setRateTouched(true)}
            onChange={event => set({ rate: event.target.value })} /></Field>
        <label className="flex min-h-11 items-center gap-2 sm:col-span-2"><input type="checkbox" checked={draft.prices_include_tax}
          onChange={event => set({ prices_include_tax: event.target.checked })} />{t`Prices already include tax`}</label>
      </div> : null}
      {gst ? <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t`GSTIN`}><input className="desk-input code-text uppercase" maxLength={15} value={draft.gstin} onChange={event => set({ gstin: event.target.value.toUpperCase(), state_code: event.target.value.slice(0, 2) })} /></Field>
        <GstinCheck makerspaceId={makerspaceId} gstin={draft.gstin} />
        <Field label={t`SAC code`}><input className="desk-input" maxLength={8} value={draft.sac_code} onChange={event => set({ sac_code: event.target.value })} /></Field>
        <Field label={t`Scheme`}><select className="desk-input" value={draft.scheme} onChange={event => set({ scheme: event.target.value as Editable["scheme"] })}>
          <option value="regular">{t`Regular`}</option><option value="composition">{t`Composition`}</option></select></Field>
        <Field label={t`Charges in other currencies`}><select className="desk-input" value={draft.foreign_currency}
          onChange={event => set({ foreign_currency: event.target.value as Editable["foreign_currency"] })}>
          <option value="no_gst">{t`Outside GST`}</option><option value="export_lut">{t`Export under LUT`}</option></select></Field>
        {draft.foreign_currency === "export_lut" ? <Field label={t`LUT number`}><input className="desk-input" maxLength={32} value={draft.lut_number} onChange={event => set({ lut_number: event.target.value })} /></Field> : null}
        <label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={draft.exempt} onChange={event => set({ exempt: event.target.checked })} />{t`Our services are exempt`}</label>
      </div> : null}
      {draft.mode !== "none" ? <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t`Invoice prefix (max 4)`}><input className="desk-input uppercase" maxLength={4} value={draft.invoice_prefix} onChange={event => set({ invoice_prefix: event.target.value.toUpperCase() })} /></Field>
        <Field label={t`Credit-note prefix (max 4)`}><input className="desk-input uppercase" maxLength={4} value={draft.credit_note_prefix} onChange={event => set({ credit_note_prefix: event.target.value.toUpperCase() })} /></Field>
      </div> : null}
      {preview.data ? <aside aria-live="polite" className="grid gap-1 rounded-xl border border-line bg-panel p-4 text-sm">
        <p className="flex items-center gap-2 font-semibold"><Receipt aria-hidden="true" size={16} />{sampleText(preview.data)}</p>
        <p>{taxableText(preview.data)}</p>
        {preview.data.components.map(item => <p key={item.code}>{componentText(item, preview.data!.currency)}</p>)}
        <p className="font-semibold">{totalText(preview.data)}</p>
        {preview.data.notes.map(note => <p key={note} className="text-muted">{note}</p>)}
      </aside> : null}
      {preview.error ? <p role="alert" className="text-sm text-danger">{financeError(preview.error)}</p> : null}
      <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
      {save.error ? <p role="alert" className="text-sm text-danger">{financeError(save.error)}</p> : null}
      {save.isSuccess && !edited ? <LiveStatus className="text-sm">{t`Tax settings saved.`}</LiveStatus> : null}
      <button type="submit" className="desk-button justify-self-start" disabled={save.isPending}>{t`Save tax settings`}</button>
    </form>
    {gst ? <div className="mt-4 flex flex-wrap items-end gap-2">
      <Field label={t`GSTR-1 month`}><input type="month" className="desk-input" value={month} onChange={event => setMonth(event.target.value)} /></Field>
      <button type="button" className="desk-button-ghost" disabled={!validMonth || download.isPending} onClick={() => download.mutate(month)}>
        {t`Download GSTR-1 JSON`}</button>
      {download.error ? <p role="alert" className="text-sm text-danger">{t`The GSTR-1 file could not be downloaded.`}</p> : null}
    </div> : null}
  </SettingsRow>;
}

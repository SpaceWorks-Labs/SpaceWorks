import { ph, t } from "@lingui/core/macro";
import { NumberTextInput, numberTextProblem } from "../../../components/ui/NumberTextInput";
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Badge, ErrorBlock, ErrorText } from "../../../components/ui";
import { placeFieldErrors } from "../../../lib/api/errors";
import { wireFieldErrors } from "../fieldErrorWiring";
import {
  collectionResults,
  createMachineType,
  getMachineTypePricing,
  getMachineTypes,
  machineKeys,
  setMachineTypePricing,
  updateMachineType,
  type MachineType,
  type MachineTypeCapabilityConfig,
  type MeteringUnit,
} from "../machinesApi";
import { CapabilityPresetListEditor } from "./machine/CapabilityPresetListEditor";
import { storeTypePricing } from "./machine/storeTypePricing";
import { usePriceDropCheck } from "../priceDrop/usePriceDropCheck";
import { UnitLimitNote, WholeSpaceFieldset, useUnitLimited } from "../units/unitLimit";
import { useStaffChargesOn } from "../useStaffChargesOn";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../lib/unsavedWork";

const meteringUnits = (): Array<{ value: MeteringUnit; label: string }> => [
  { value: "weight", label: t`Weight (grams)` },
  { value: "volume", label: t`Volume (milliliters)` },
  { value: "length", label: t`Length (millimeters)` },
  { value: "count", label: t`Count` },
  { value: "minutes", label: t`Minutes` },
];
const defaultConfig: MachineTypeCapabilityConfig = { metering_unit: "count", requires_booking: false };

function configFor(machineType: MachineType): MachineTypeCapabilityConfig {
  const config = machineType.capability_config;
  return config && meteringUnits().some((unit) => unit.value === config.metering_unit)
    ? config
    : defaultConfig;
}

type PresetKey = "accepted_materials" | "accepted_colours";

function withPresetList(config: MachineTypeCapabilityConfig, key: PresetKey, values: string[]) {
  if (values.length) return { ...config, [key]: values };
  const next = { ...config };
  delete next[key];
  return next;
}

function CapabilityPresetEditors({ config, disabled = false, onChange }: {
  config: MachineTypeCapabilityConfig;
  disabled?: boolean;
  onChange: (config: MachineTypeCapabilityConfig) => void;
}) {
  return <div className="grid gap-2 md:grid-cols-2">
    <CapabilityPresetListEditor
      label={t`Materials`}
      kind="material"
      values={config.accepted_materials ?? []}
      disabled={disabled}
      onChange={(values) => onChange(withPresetList(config, "accepted_materials", values))}
    />
    <CapabilityPresetListEditor
      label={t`Colours`}
      kind="colour"
      values={config.accepted_colours ?? []}
      disabled={disabled}
      onChange={(values) => onChange(withPresetList(config, "accepted_colours", values))}
    />
  </div>;
}

/** `null`: not touched, so the stored rate shows. An emptied field stays empty (screens-02a F22). */
type PricingDraft = { rate: string | null; flatFee: string | null; paymentEnabled: boolean | null };
type TypeDraft = { name: string; icon: string; config: MachineTypeCapabilityConfig };
/** A draft as text to compare: the database gives the keys of the settings back in its own order. */
const draftText = ({ name, icon, config }: TypeDraft) => JSON.stringify([name, icon, Object.entries(config).sort(([a], [b]) => a < b ? -1 : 1)]);
const blankPricing = (): PricingDraft => ({ rate: null, flatFee: null, paymentEnabled: null });

function PricingEditor({ makerspaceId, machineType, currency, canConfigure, draft, onDraftChange }: {
  makerspaceId: number; machineType: MachineType; currency: string; canConfigure: boolean; draft: PricingDraft; onDraftChange: (value: PricingDraft) => void;
}) {
  const queryClient = useQueryClient();
  const pricing = useQuery({ queryKey: machineKeys.pricing(makerspaceId), queryFn: () => getMachineTypePricing(makerspaceId), enabled: canConfigure });
  const row = pricing.data?.results.find((item) => item.machine_type_id === machineType.id);
  const { rate, flatFee, paymentEnabled } = draft;
  const setRate = (rate: string) => onDraftChange({ ...draft, rate });
  const setFlatFee = (flatFee: string) => onDraftChange({ ...draft, flatFee });
  const setPaymentEnabled = (paymentEnabled: boolean) => onDraftChange({ ...draft, paymentEnabled });
  const shownRate = rate ?? row?.rate_per_unit ?? "0.00";
  const shownFlatFee = flatFee ?? row?.flat_fee ?? "0.00";
  const payload = () => ({
    rate_per_unit: shownRate,
    flat_fee: shownFlatFee,
    payment_enabled: paymentEnabled ?? row?.payment_enabled ?? false,
    expected_updated_at: row?.updated_at,
  });
  const mutation = useMutation({
    mutationFn: (_sent: PricingDraft) => setMachineTypePricing(makerspaceId, machineType.id, payload()),
    // Saved text is no longer typed text: from here on the row follows the server again (screens-02b-r3 F1).
    onSuccess: async (result, sent) => { await storeTypePricing(queryClient, makerspaceId, result); if (draft === sent) onDraftChange(blankPricing()); },
  });
  // Lane L24: a cheaper type price may owe prepaid jobs not started yet a refund.
  const drop = usePriceDropCheck(makerspaceId);
  const save = async () => {
    const path = `/admin/makerspace/${makerspaceId}/machine-type-pricing/${machineType.id}`;
    if (await drop.check(path, "PUT", payload())) mutation.mutate(draft);
  };
  const shownEnabled = paymentEnabled ?? row?.payment_enabled ?? false;
  // #184: with machine charges off the rate card is not edited here (stored rates stay).
  const chargesOn = useStaffChargesOn("machines", makerspaceId);
  // Only what was typed is checked: a stored price is always one the server accepted (line-web-04b r6).
  const priceBad = [rate, flatFee].some(text => text != null && (!text.trim() || numberTextProblem(text, { money: true, currency })));

  if (!canConfigure || !chargesOn) return null;
  // UX-B: until the stored rate card has loaded, the inputs would show 0.00 and Save would overwrite the real prices.
  if (pricing.isLoading) return <LogoLoader label={t`Loading pricing...`} size={48} className="min-h-16 py-3" />;
  if (!pricing.isSuccess) return <ErrorBlock error={pricing.error} resource={t`pricing`} onRetry={() => { void pricing.refetch(); }} />;
  return <WholeSpaceFieldset makerspaceId={makerspaceId}><div className="grid gap-2 rounded-lg bg-bg p-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto_auto] md:items-end">
    <label className="eyebrow grid gap-1">{t`Rate per unit (${currency})`}<NumberTextInput money currency={currency} className="desk-input" min="0" step="any" value={shownRate} onChange={text => setRate(text)} />
    </label>
    <label className="eyebrow grid gap-1">{t`Flat fee (${currency})`}<NumberTextInput money currency={currency} className="desk-input" min="0" step="any" value={shownFlatFee} onChange={text => setFlatFee(text)} />
    </label>
    <label className="eyebrow flex items-center gap-2"><input type="checkbox" checked={shownEnabled} onChange={(event) => setPaymentEnabled(event.target.checked)} /> {t` Enable payment`}</label>
    <button className="desk-button-primary" type="button" onClick={() => { void save(); }} disabled={mutation.isPending || drop.checking || priceBad}>{mutation.isPending ? <><BoxArt size={16} mono />{t`Saving...`}</> : t`Save pricing`}</button>
    {mutation.isSuccess ? <p className="text-xs text-success-ink md:col-span-4">{t`Pricing saved.`}</p> : null}
    {mutation.error instanceof Error ? <div className="md:col-span-4"><ErrorText message={mutation.error.message} /></div> : null}
    {drop.dialog}
  </div></WholeSpaceFieldset>;
}

function CustomTypeRow({ makerspaceId, machineType, canConfigure, canEdit, currency, draft, onDraftChange, onSaved, pricingDraft, onPricingChange }: {
  makerspaceId: number; machineType: MachineType; canConfigure: boolean; canEdit: boolean; currency: string; draft: TypeDraft; onDraftChange: (value: TypeDraft) => void; onSaved: (sent: TypeDraft) => void; pricingDraft: PricingDraft; onPricingChange: (value: PricingDraft) => void;
}) {
  const queryClient = useQueryClient();
  const { name, icon, config } = draft;
  const setName = (name: string) => onDraftChange({ ...draft, name });
  const setIcon = (icon: string) => onDraftChange({ ...draft, icon });
  const setConfig = (config: MachineTypeCapabilityConfig) => onDraftChange({ ...draft, config });
  const rename = useMutation({
    mutationFn: (sent: TypeDraft) => updateMachineType(makerspaceId, machineType.id, { name: sent.name.trim(), icon: sent.icon.trim(), capability_config: sent.config }),
    // The reloaded row takes over as the server stored it (trimmed, in its own order); text typed during the save stays.
    onSuccess: async (_saved, sent) => {
      const key = machineKeys.types(makerspaceId);
      await Promise.all([queryClient.invalidateQueries({ queryKey: key }), queryClient.invalidateQueries({ queryKey: machineKeys.list(makerspaceId) })]);
      if (queryClient.getQueryState(key)?.status !== "error") onSaved(sent); // without the new row the old name would come back
    },
  });
  return <div className="border-t border-line p-3 first:border-t-0">
    <form className="grid gap-2 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_auto] md:items-end" onSubmit={(event) => { event.preventDefault(); rename.mutate(draft); }}>
      <label className="eyebrow grid gap-1">{t`Name`}<input className="desk-input" value={name} disabled={!canEdit} onChange={(event) => setName(event.target.value)} required /></label>
      <label className="eyebrow grid gap-1">{t`Icon`}<input className="desk-input" value={icon} disabled={!canEdit} onChange={(event) => setIcon(event.target.value)} placeholder={t`Optional icon`} /></label>
      <label className="eyebrow grid gap-1">{t`Metering unit`}<select className="desk-input" value={config.metering_unit} disabled={!canEdit} onChange={(event) => setConfig({ ...config, metering_unit: event.target.value as MeteringUnit })}>{meteringUnits().map((unit) => <option key={unit.value} value={unit.value}>{unit.label}</option>)}</select></label>
      {canEdit ? <button className="desk-button-primary" type="submit" disabled={rename.isPending || !name.trim()}>{rename.isPending ? <><BoxArt size={16} mono />{t`Saving...`}</> : t`Save type`}</button> : null}
      <label className="eyebrow flex items-center gap-2 md:col-span-4"><input type="checkbox" checked={config.requires_booking} disabled={!canEdit} onChange={(event) => setConfig({ ...config, requires_booking: event.target.checked })} />{t`Requires booking`}</label>
      <div className="md:col-span-4"><CapabilityPresetEditors config={config} disabled={!canEdit} onChange={setConfig} /></div>
      <p className="text-xs text-muted md:col-span-4">{t`Slug: ${ph({ machineTypeSlug: machineType.slug })} (fixed)`}</p>
      {rename.error instanceof Error ? <p className="text-sm text-danger md:col-span-4">{rename.error.message}</p> : null}
    </form>
    <PricingEditor makerspaceId={makerspaceId} machineType={machineType} currency={currency} canConfigure={canConfigure} draft={pricingDraft} onDraftChange={onPricingChange} />
  </div>;
}

export function MachineTypesPanel({ makerspaceId, canConfigureMachineTypes, visible = true }: { makerspaceId: number; canConfigureMachineTypes: boolean; visible?: boolean }) {
  const queryClient = useQueryClient();
  const [typeDrafts, setTypeDrafts] = useState<Record<number, TypeDraft>>({});
  const [priceDrafts, setPriceDrafts] = useState<Record<number, PricingDraft>>({});
  const priceFor = (id: number) => priceDrafts[id] ?? blankPricing();
  const changePrice = (id: number, value: PricingDraft) => setPriceDrafts(current => ({ ...current, [id]: value }));
  const dropDraft = (id: number, sent: TypeDraft) => setTypeDrafts(({ [id]: draft, ...rest }) => !draft || draft === sent ? rest : { ...rest, [id]: draft });
  const [slug, setSlug] = useState("");
  const [name, setName] = useState("");
  const [icon, setIcon] = useState("");
  const [config, setConfig] = useState(defaultConfig);
  const machineTypes = useQuery({ queryKey: machineKeys.types(makerspaceId), queryFn: () => getMachineTypes(makerspaceId) });
  const pricing = useQuery({ queryKey: machineKeys.pricing(makerspaceId), queryFn: () => getMachineTypePricing(makerspaceId), enabled: canConfigureMachineTypes });
  const create = useMutation({
    mutationFn: () => createMachineType(makerspaceId, { slug: slug.trim(), name: name.trim(), icon: icon.trim(), capability_config: config }),
    onSuccess: async () => { setSlug(""); setName(""); setIcon(""); setConfig(defaultConfig); await queryClient.invalidateQueries({ queryKey: machineKeys.types(makerspaceId) }); },
  });
  const types = collectionResults(machineTypes.data);
  const storedType = (type: MachineType): TypeDraft => ({ name: type.name, icon: type.icon, config: configFor(type) });
  // The rows below the new type hold typed text too: a type's name, icon and lists, and its prices.
  useUnsavedWork([slug, name, icon].some(Boolean) || types.some(type => [priceDrafts[type.id]?.rate, priceDrafts[type.id]?.flatFee].some(text => text != null)
    || type.id in typeDrafts && draftText(typeDrafts[type.id]) !== draftText(storedType(type))));
  const currency = pricing.data?.currency ?? t`Currency`;
  const chargesOn = useStaffChargesOn("machines", makerspaceId);
  // UX-B: a create 400 sits on the field it names; anything else (the capability config, a refusal) stays in the alert.
  const placed = placeFieldErrors(create.error, ["slug", "name", "icon"]);
  const wire = wireFieldErrors(placed.on, useId());

  // Every unit's machines use these types, so a role limited to one unit reads them (decision 2296).
  const limited = useUnitLimited(makerspaceId, visible && canConfigureMachineTypes);
  if (!visible) return null;
  return <details id="machine-type-settings" className="mb-4 overflow-hidden rounded-xl border border-line bg-panel">
    <summary className="min-h-11 cursor-pointer bg-surface px-4 py-3 text-sm font-semibold text-ink">{t`Machine types and pricing`}</summary>
    <div className="grid gap-3 p-3">
      <p className="text-sm text-muted">{t`Structural configuration is fixed for built-in types.`}{chargesOn ? t` Prices are makerspace-specific and use the default currency shown beside each amount.` : ""}</p>
      {chargesOn ? null : <p className="text-sm text-muted">{t`Machine charges are off in this space, so machine use is free.`}</p>}
      <p className="text-sm text-muted">{t`When machine time booking is on, a member must have a booking to start a session on a type that requires one. While it is off, the setting is saved but has no effect. Service requests never need a booking.`}</p>
      {limited ? <UnitLimitNote /> : canConfigureMachineTypes ? <form className="grid gap-2 rounded-xl border border-line bg-bg p-3 md:grid-cols-4 md:items-end" onSubmit={(event) => { event.preventDefault(); create.mutate(); }}>
        <label className="eyebrow grid gap-1">{t`Slug`}<input className="desk-input" value={slug} onChange={(event) => setSlug(event.target.value)} placeholder="laser-cutter" required {...wire("slug").control} />{wire("slug").message}</label>
        <label className="eyebrow grid gap-1">{t`Name`}<input className="desk-input" value={name} onChange={(event) => setName(event.target.value)} placeholder={t`Laser cutter`} required {...wire("name").control} />{wire("name").message}</label>
        <label className="eyebrow grid gap-1">{t`Icon`}<input className="desk-input" value={icon} onChange={(event) => setIcon(event.target.value)} placeholder={t`Optional icon`} {...wire("icon").control} />{wire("icon").message}</label>
        <label className="eyebrow grid gap-1">{t`Metering unit`}<select className="desk-input" value={config.metering_unit} onChange={(event) => setConfig({ ...config, metering_unit: event.target.value as MeteringUnit })}>{meteringUnits().map((unit) => <option key={unit.value} value={unit.value}>{unit.label}</option>)}</select></label>
        <label className="eyebrow flex items-center gap-2"><input type="checkbox" checked={config.requires_booking} onChange={(event) => setConfig({ ...config, requires_booking: event.target.checked })} />{t`Requires booking`}</label>
        <button className="desk-button-primary" type="submit" disabled={create.isPending || !slug.trim() || !name.trim()}>{create.isPending ? <><BoxArt size={16} mono />{t`Creating...`}</> : t`Create type`}</button>
        <div className="md:col-span-4"><CapabilityPresetEditors config={config} onChange={setConfig} /></div>
        {placed.general ? <p role="alert" className="text-sm text-danger md:col-span-4">{placed.general}</p> : null}
      </form> : <p className="text-sm text-muted">{t`You have read-only access to machine types and pricing.`}</p>}
      {machineTypes.isLoading ? <LogoLoader size={48} className="min-h-20 py-3" /> : null}
      {machineTypes.error instanceof Error ? <p className="text-sm text-danger">{machineTypes.error.message}</p> : null}
      {types.length ? <div className="overflow-hidden rounded-xl border border-line">{types.map((machineType) => machineType.is_builtin || machineType.makerspace === null ? <div key={machineType.id} className="grid gap-2 border-t border-line p-3 first:border-t-0"><div className="flex flex-wrap items-center justify-between gap-2"><span><strong className="block text-sm text-ink">{machineType.name}</strong><span className="text-xs text-muted">{machineType.icon || t`No icon`} · {machineType.slug} · {configFor(machineType).metering_unit} · {configFor(machineType).requires_booking ? t`requires booking` : t`no booking needed`}</span></span><Badge tone="neutral">{t`Built-in · structural config read-only`}</Badge></div><PricingEditor makerspaceId={makerspaceId} machineType={machineType} currency={currency} canConfigure={canConfigureMachineTypes} draft={priceFor(machineType.id)} onDraftChange={value => changePrice(machineType.id, value)} /></div> : <CustomTypeRow key={machineType.id} makerspaceId={makerspaceId} machineType={machineType} canConfigure={canConfigureMachineTypes} canEdit={canConfigureMachineTypes && !limited} currency={currency} draft={typeDrafts[machineType.id] ?? storedType(machineType)} onDraftChange={value => setTypeDrafts(current => ({ ...current, [machineType.id]: value }))} onSaved={sent => dropDraft(machineType.id, sent)} pricingDraft={priceFor(machineType.id)} onPricingChange={value => changePrice(machineType.id, value)} />)}</div> : null}
    </div>
  </details>;
}

import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import type { ReactNode } from "react";
import { Field, SegmentedControl, SettingsRow, StatusPill } from "../../../components/ui";
import { ProductMasterFields } from "./ProductMasterFields";
import type { Category } from "./shared";
import { countProblems, type ItemForm } from "./InventoryPanelShared";
import { publicPreviewAvailability } from "./InventoryPublicPreview";
import { InventoryLendingFlags, type LendingFlagSpace } from "./InventoryLendingFlags";
function statusLabel(code?: string) {
 return code === "Unavailable" ? t`Unavailable` : code === "Limited" ? t`Limited` : t`Available`;
}
/** Decision 1091/1092: on an existing item the tracking mode is read-only here; `onConvert` opens the explicit,
 *  audited conversion. `readOnly` renders the fields for a role that can view inventory but not edit it. */
export function InventoryItemFields({ form, setForm, categories, includeQuantities = false, error, children, makerspace, onConvert, readOnly = false, fieldErrors: serverErrors = {} }: {
 form: ItemForm; setForm: (updater: (current: ItemForm) => ItemForm) => void; categories: Category[];
 includeQuantities?: boolean; error?: string; children?: ReactNode; makerspace?: LendingFlagSpace;
 onConvert?: () => void; readOnly?: boolean; fieldErrors?: Record<string, string>;
}) {
 const fieldErrors: Record<string, string | undefined> = { ...serverErrors, ...(readOnly ? {} : countProblems(form, includeQuantities)) };
 const availability = publicPreviewAvailability(form);
 const preview = !form.is_public ? t`Not in the public catalogue` : availability === null ? t`Availability hidden` : availability.mode === "exact_count" ? t`${ph({ availabilityCount: availability.count ?? 0 })} available` : statusLabel(availability.label);
 const countGateOpen = form.is_public && form.public_availability_mode === "exact_count";
 return <fieldset disabled={readOnly} className="m-0 min-w-0 border-0 p-0"><div className="divide-y divide-line">
   {readOnly ? <p role="note" className="pb-4 text-sm text-muted">{t`You can view this item. Changing it needs the Edit inventory permission; ask a Space Manager.`}</p> : null}
   <SettingsRow label={t`Name and description`} helper={t`Help members recognise this item.`}><div className="grid gap-4">
     <Field label={t`Name`} error={fieldErrors.name}><input className="desk-input" required placeholder={t`e.g. Soldering iron`} value={form.name} onChange={e => setForm(c => ({ ...c, name: e.target.value }))} /></Field>
     <Field label={t`Description`}><textarea className="desk-input min-h-24" placeholder={t`Optional notes`} value={form.description} onChange={e => setForm(c => ({ ...c, description: e.target.value }))} /></Field>
   </div></SettingsRow>
   <SettingsRow label={t`Category and tracking`}><div className="grid gap-4">
     <Field label={t`Category`}><select className="desk-input" value={form.category} onChange={e => setForm(c => ({ ...c, category: e.target.value }))}><option value="">{t`Uncategorized`}</option>{categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}</select></Field>
     {includeQuantities ? <Field label={t`Tracking mode`} error={fieldErrors.tracking_mode}><select className="desk-input" value={form.tracking_mode} onChange={e => setForm(c => ({ ...c, tracking_mode: e.target.value, ...(e.target.value === "individual" ? { available_quantity: c.total_quantity } : {}), ...(e.target.value !== "quantity" && c.is_consumable ? { is_consumable: false } : {}) }))}><option value="quantity">{t`Quantity`}</option><option value="individual">{t`Individual`}</option></select></Field>
      : <div className="grid gap-2"><p className="text-sm font-medium text-ink">{t`Tracking mode`}</p>
        <p className="text-sm text-muted">{form.tracking_mode === "individual" ? t`Individual units: each unit has its own record and QR label.` : t`Count: one shared quantity for identical parts.`}</p>
        {onConvert && !readOnly ? <button type="button" className="desk-button justify-self-start" onClick={onConvert}>{form.tracking_mode === "individual" ? t`Change to a count…` : t`Change to individual units…`}</button> : null}</div>}
   </div></SettingsRow>
   <SettingsRow label={t`Storage and ordering`} helper={t`Storage locations stay private to staff.`}><div className="grid gap-4">
     <Field label={t`Storage location`}><input className="desk-input" placeholder={t`e.g. Shelf B3`} value={form.storage_location} onChange={e => setForm(c => ({ ...c, storage_location: e.target.value }))} /></Field>
     <ProductMasterFields form={form} setForm={setForm} errors={fieldErrors} />
   </div></SettingsRow>
   <InventoryLendingFlags form={form} setForm={setForm} makerspace={makerspace} />
   <SettingsRow label={t`Borrowing terms`}><Field label={t`Public borrowing terms`}><textarea className="desk-input min-h-24" maxLength={2000} placeholder={t`For example: return clean; bring required accessories.`} value={form.borrowing_terms} onChange={e => setForm(c => ({ ...c, borrowing_terms: e.target.value }))} /></Field></SettingsRow>
   {includeQuantities && form.tracking_mode === "individual" ? <SettingsRow label={t`Starting stock`} helper={t`One unit record is created per item, all in stock. You can add QR labels afterwards.`}>
     {/* INV-FLOWS: an individual item's starting stock is its units, so total and available are one number. */}
     <Field label={t`Units to create`} error={fieldErrors.total_quantity ?? fieldErrors.available_quantity}><NumberTextInput className="desk-input" min="0" value={form.total_quantity} onChange={text => { const units = text; setForm(c => ({ ...c, total_quantity: units, available_quantity: units })); }} /></Field>
   </SettingsRow> : includeQuantities ? <SettingsRow label={t`Starting stock`}><div className="grid gap-4">
     <Field label={t`Total quantity`} error={fieldErrors.total_quantity}><NumberTextInput className="desk-input" min="0" value={form.total_quantity} onChange={text => setForm(c => ({ ...c, total_quantity: text }))} /></Field>
     <Field label={t`Available quantity`} error={fieldErrors.available_quantity}><NumberTextInput className="desk-input" min="0" value={form.available_quantity} onChange={text => setForm(c => ({ ...c, available_quantity: text }))} /></Field>
   </div></SettingsRow> : null}
   <SettingsRow label={t`Public visibility`} helper={t`Exact counts appear only when Show count is enabled.`}><div className="grid gap-4">
     <label className="inline-flex min-h-11 items-center gap-2"><input type="checkbox" checked={form.is_public} onChange={e => setForm(c => ({ ...c, is_public: e.target.checked }))} />{t`Public`}</label>
     <SegmentedControl label={t`Public visibility`} value={form.public_availability_mode} options={[{ value: "exact_count", label: t`Exact count` }, { value: "status_only", label: t`Status only` }, { value: "hidden", label: t`Hidden` }]} onChange={value => setForm(c => ({ ...c, public_availability_mode: value }))} />
     <label className="inline-flex min-h-11 items-center gap-2"><input type="checkbox" checked={form.show_public_count} disabled={!countGateOpen} aria-describedby="show-count-help" onChange={e => setForm(c => ({ ...c, show_public_count: e.target.checked }))} />{t`Show count`}</label>
     <p id="show-count-help" className={countGateOpen && !form.show_public_count ? "text-sm text-warn-ink" : "text-sm text-muted"}>{!countGateOpen ? t`Show count applies only to a public item set to Exact count.` : form.show_public_count ? t`Members see the exact number available.` : t`Count hidden: members see only a status (Available, Limited or Unavailable) until Show count is on.`}</p>
     <label className="inline-flex min-h-11 items-center gap-2"><input type="checkbox" checked={form.public_self_checkout_enabled} onChange={e => setForm(c => ({ ...c, public_self_checkout_enabled: e.target.checked }))} />{t`Self checkout`}</label>
     <StatusPill label={preview} />
   </div></SettingsRow>
   <SettingsRow label={t`Kit components and photo`}><div className="grid gap-4">
     {includeQuantities ? <p className="text-sm text-muted">{t`Save this item to add a photo. It will open for editing after it's created.`}</p> : null}{children}
   </div></SettingsRow>
   {error ? <p role="alert" className="pt-4 text-sm text-danger">{error}</p> : null}
 </div></fieldset>;
}

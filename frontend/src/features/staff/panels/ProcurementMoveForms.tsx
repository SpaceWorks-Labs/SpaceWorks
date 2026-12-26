import { t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { useId, useState } from "react";
import { Field, SegmentedControl } from "../../../components/ui";
import { ProductSearchPicker } from "../handover/LoanPickers";
import type { ProductOption } from "../DirectLoansTypes";
import { ContainerSearchPicker } from "./SearchPickers";

type PrinterOption = { id: number; name: string };

export type ContainerOption = { id: number; label: string };
export type HardwareMode = "create" | "topup";
export type PrintingTarget = "spool" | "printer";

export type HardwareForm = {
  mode: HardwareMode;
  quantity: string;
  productId: string;
  name: string;
  description: string;
  category: string;
  box: string;
  trackingMode: "quantity" | "individual";
  isPublic: boolean;
  publicAvailabilityMode: "exact_count" | "status_only" | "hidden";
  showPublicCount: boolean;
  publicSelfCheckoutEnabled: boolean;
};

export type PrintingForm = {
  target: PrintingTarget;
  printerId: string;
  material: string;
  color: string;
  brand: string;
  initialWeight: string;
  remainingWeight: string;
  printerName: string;
  printerModel: string;
  printerStatus: "active" | "maintenance" | "offline";
};

export function HardwareMoveForm({ form, setForm, makerspaceId, categories }: {
  form: HardwareForm;
  setForm: (form: HardwareForm) => void;
  makerspaceId: number;
  categories: { id: number; name: string }[];
}) {
  // UX-PRO-FIX-2 R3: the product and the container are found by server search, not 1000-row selects.
  const [product, setProduct] = useState<ProductOption | null>(null);
  const countHelpId = useId();
  // UX-B P2: the same Show-count gate and warning as the item editor (InventoryItemFields): an exact count is
  // shown only for a public item in Exact count mode, so Show count is off-limits otherwise.
  const countGateOpen = form.isPublic && form.publicAvailabilityMode === "exact_count";
  return (
    <div className="grid gap-3">
      <SegmentedControl label={t`Inventory destination`} value={form.mode} options={[{ value: "create", label: t`Create item` }, { value: "topup", label: t`Top up` }]} onChange={mode => setForm({ ...form, mode: mode as HardwareMode })} />
      <Field label={t`Quantity`}><NumberTextInput className="desk-input" min="1" value={form.quantity} onChange={text => setForm({ ...form, quantity: text })} /></Field>
      {form.mode === "topup" ? (
        <ProductSearchPicker makerspaceId={makerspaceId} label={t`Existing product`} value={product && String(product.id) === form.productId ? product : null}
          onChange={(next) => { setProduct(next); setForm({ ...form, productId: next ? String(next.id) : "" }); }} />
      ) : (
        <>
          <div className="grid gap-2 sm:grid-cols-2">
            <Field label={t`Name`}><input className="desk-input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label={t`Tracking mode`}><select className="desk-input" value={form.trackingMode} onChange={(e) => setForm({ ...form, trackingMode: e.target.value as HardwareForm["trackingMode"] })}><option value="quantity">{t`Quantity`}</option><option value="individual">{t`Individual`}</option></select></Field>
          </div>
          <Field label={t`Description`}><textarea className="desk-input h-20" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          <div className="grid gap-2 sm:grid-cols-2">
            <Field label={t`Category`}><select className="desk-input" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}><option value="">{t`Uncategorized`}</option>{categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}</select></Field>
            <ContainerSearchPicker makerspaceId={makerspaceId} label={t`Container`} activeOnly value={form.box} onChange={(box) => setForm({ ...form, box })} />
          </div>
          <div className="flex flex-wrap gap-x-6">
            <Check label={t`Public`} checked={form.isPublic} onChange={(value) => setForm({ ...form, isPublic: value })} />
            <Check label={t`Self checkout`} checked={form.publicSelfCheckoutEnabled} onChange={(value) => setForm({ ...form, publicSelfCheckoutEnabled: value })} />
          </div>
          <div className="grid gap-2">
            <Field label={t`Visibility`}><select className="desk-input" value={form.publicAvailabilityMode} onChange={(e) => setForm({ ...form, publicAvailabilityMode: e.target.value as HardwareForm["publicAvailabilityMode"] })}><option value="status_only">{t`Status only`}</option><option value="exact_count">{t`Exact count`}</option><option value="hidden">{t`Hidden`}</option></select></Field>
            <Check label={t`Show count`} checked={form.showPublicCount} disabled={!countGateOpen} describedBy={countHelpId} onChange={(value) => setForm({ ...form, showPublicCount: value })} />
            <p id={countHelpId} className={countGateOpen && !form.showPublicCount ? "text-sm text-warn-ink" : "text-sm text-muted"}>{!countGateOpen ? t`Show count applies only to a public item set to Exact count.` : form.showPublicCount ? t`Members see the exact number available.` : t`Count hidden: members see only a status (Available, Limited or Unavailable) until Show count is on.`}</p>
          </div>
        </>
      )}
    </div>
  );
}

export function PrintingMoveForm({ form, setForm, printers }: { form: PrintingForm; setForm: (form: PrintingForm) => void; printers: PrinterOption[] }) {
  return (
    <div className="grid gap-3">
      <SegmentedControl label={t`Printing destination`} value={form.target} options={[{ value: "spool", label: t`Spool` }, { value: "printer", label: t`Printer` }]} onChange={target => setForm({ ...form, target: target as PrintingTarget })} />
      {form.target === "spool" ? (
        <>
          <Field label={t`Printer`}><select className="desk-input" value={form.printerId} onChange={(e) => setForm({ ...form, printerId: e.target.value })}><option value="">{t`Unassigned printer`}</option>{printers.map((printer) => <option key={printer.id} value={printer.id}>{printer.name}</option>)}</select></Field>
          <div className="grid gap-2 sm:grid-cols-2"><Field label={t`Material`}><input className="desk-input" value={form.material} onChange={(e) => setForm({ ...form, material: e.target.value })} /></Field><Field label={t`Brand`}><input className="desk-input" value={form.brand} onChange={(e) => setForm({ ...form, brand: e.target.value })} /></Field></div>
          <Field label={t`Color`}><input className="desk-input" value={form.color} onChange={(event) => setForm({ ...form, color: event.target.value })} /></Field>
          <div className="grid gap-2 sm:grid-cols-2">
            <Field label={t`Initial weight (g)`}><NumberTextInput decimals={2} className="desk-input" min="0" step="0.01" value={form.initialWeight} onChange={text => setForm({ ...form, initialWeight: text, remainingWeight: form.remainingWeight || text })} /></Field>
            <Field label={t`Remaining weight (g)`}><NumberTextInput decimals={2} className="desk-input" min="0" step="0.01" value={form.remainingWeight} onChange={text => setForm({ ...form, remainingWeight: text })} /></Field>
          </div>
        </>
      ) : (
        <>
          <Field label={t`Printer name`}><input className="desk-input" value={form.printerName} onChange={(e) => setForm({ ...form, printerName: e.target.value })} /></Field>
          <div className="grid gap-2 sm:grid-cols-2"><Field label={t`Model`}><input className="desk-input" value={form.printerModel} onChange={(e) => setForm({ ...form, printerModel: e.target.value })} /></Field><Field label={t`Status`}><select className="desk-input" value={form.printerStatus} onChange={(e) => setForm({ ...form, printerStatus: e.target.value as PrintingForm["printerStatus"] })}><option value="active">{t`Active`}</option><option value="maintenance">{t`Maintenance`}</option><option value="offline">{t`Offline`}</option></select></Field></div>
        </>
      )}
    </div>
  );
}

function Check({ label, checked, onChange, disabled, describedBy }: { label: string; checked: boolean; onChange: (value: boolean) => void; disabled?: boolean; describedBy?: string }) {
  return <label className="inline-flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={checked} disabled={disabled} aria-describedby={describedBy} onChange={(event) => onChange(event.target.checked)} /> {label}</label>;
}

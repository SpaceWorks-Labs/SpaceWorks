import { t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { Field } from "../../../components/ui";
import type { ItemForm } from "./InventoryPanelShared";

export function ProductMasterFields({ form, setForm, errors = {} }: {
  form: ItemForm; setForm: (update: (current: ItemForm) => ItemForm) => void; errors?: Record<string, string | undefined>;
}) {
  const fields = [["manufacturer", t`Manufacturer`], ["model", t`Model`], ["sku", t`SKU`],
    ["barcode", t`Barcode`], ["supplier", t`Supplier company`]] as const;
  return <fieldset className="grid gap-3 rounded-md border border-line p-3">
    <legend className="text-sm font-medium text-ink">{t`Product master data`}</legend>
    <div className="grid gap-2 sm:grid-cols-2">{fields.map(([key, label]) => <Field key={key} label={label}>
      <input className="desk-input" value={form[key]} maxLength={key === "sku" || key === "barcode" ? 100 : 200}
        onChange={(event) => setForm((current) => ({ ...current, [key]: event.target.value }))} />
    </Field>)}</div>
    <p className="text-xs text-muted">{t`Use a supplier company name. Keep personal contact details in the existing private procurement records.`}</p>
    <div className="grid gap-2 sm:grid-cols-2">
      <Field label={t`Reorder point`} error={errors.reorder_point}><NumberTextInput className="desk-input" min="0" step="1" value={form.reorder_point}
        onChange={text => setForm((current) => ({ ...current, reorder_point: text }))} /></Field>
      <Field label={t`Reorder quantity`} error={errors.reorder_quantity}><NumberTextInput className="desk-input" min="0" step="1" value={form.reorder_quantity}
        onChange={text => setForm((current) => ({ ...current, reorder_quantity: text }))} /></Field>
    </div>
    <p className="text-xs text-muted">{t`A reorder point of 0 disables alerts and suggestions. Set a reorder quantity to create procurement drafts.`}</p>
  </fieldset>;
}

import { t } from "@lingui/core/macro";
import { Field as FormField } from "../../../components/ui";
import { fields, type Field, type Mapping } from "./BulkImportHelpers";
import { ADVANCED_FIELDS, fieldLabel } from "./bulkImportFieldLabels";

/** "Match columns": every field by its translated name and a hint; rare fields folded under "Advanced" (F12). */
export function BulkImportMapStep({ headers, mapping, onChange }: {
  headers: string[]; mapping: Mapping; onChange: (field: Field, header: string | undefined) => void;
}) {
  const picker = (field: Field) => <FormField key={field} label={fieldLabel(field).label} hint={fieldLabel(field).hint}>
    <select className="desk-input" value={mapping[field] ?? ""} onChange={event => onChange(field, event.target.value || undefined)}>
      <option value="">{t`Do not import`}</option>{headers.map(header => <option key={header} value={header}>{header}</option>)}
    </select></FormField>;
  const advanced = fields.filter(field => ADVANCED_FIELDS.includes(field));
  return <div className="grid gap-4">
    <div className="grid gap-4 sm:grid-cols-2">{fields.filter(field => !ADVANCED_FIELDS.includes(field)).map(picker)}</div>
    <details open={advanced.some(field => mapping[field])}><summary className="desk-button-ghost">{t`Advanced`}</summary>
      <div className="mt-3 grid gap-4 sm:grid-cols-2">{advanced.map(picker)}</div></details>
  </div>;
}

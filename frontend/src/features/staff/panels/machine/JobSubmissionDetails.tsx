import { t } from "@lingui/core/macro";

import { KeyValueCard, type KeyValueCardProps } from "../../../../components/ui/KeyValueCard";
import { formatNumber } from "../../../../lib/format";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function settingValue(value: unknown) {
  if (typeof value === "number") return formatNumber(value);
  if (typeof value === "boolean") return value ? t`Yes` : t`No`;
  return typeof value === "string" ? value : JSON.stringify(value);
}

export function JobSubmissionDetails({ payload, description }: { payload: unknown; description?: string }) {
  if (!isRecord(payload)) return null;
  const items: KeyValueCardProps["items"] = [];
  const { project_brief, preferred_settings, requested_material, requested_color, no_filament_preference, quantity, estimated_grams } = payload;
  if (typeof project_brief === "string" && project_brief.trim() && project_brief !== description) {
    items.push({ label: t`Project brief`, value: <span className="whitespace-pre-wrap">{project_brief}</span> });
  }
  if (no_filament_preference === true) items.push({ label: t`Filament`, value: t`No preference` });
  if (typeof requested_material === "string" && requested_material) items.push({ label: t`Material`, value: requested_material });
  if (typeof requested_color === "string" && requested_color) items.push({ label: t`Colour`, value: requested_color });
  if (typeof quantity === "number") items.push({ label: t`Quantity`, value: formatNumber(quantity) });
  if ((typeof estimated_grams === "number" || typeof estimated_grams === "string") && Number.isFinite(Number(estimated_grams))) {
    const grams = formatNumber(Number(estimated_grams));
    items.push({ label: t`Estimated material`, value: t`${grams} g` });
  }
  if (isRecord(preferred_settings) && Object.keys(preferred_settings).length) {
    items.push({ label: t`Slicer settings`, value: <dl>
      {Object.entries(preferred_settings).map(([name, value]) => <div className="flex flex-wrap justify-end gap-2" key={name}>
        <dt className="text-muted">{name}</dt><dd>{settingValue(value)}</dd>
      </div>)}
    </dl> });
  }
  return items.length ? <KeyValueCard title={t`Submitted details`} items={items} /> : null;
}

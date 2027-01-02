import { t } from "@lingui/core/macro";

import { Field } from "../../../components/ui";
import { useGroupingDimensions, type GroupingDimension } from "../groupings/groupingsApi";

/** Decision 975: an invite link may preset a grouping value per dimension; the invitation wins over the joiner's own choice.
 * The value is `{ "<dimension id>": value id }`; an unset dimension is simply absent. Renders nothing while groupings are off. */
export function InviteGroupingPresets({ makerspaceId, value, onChange }: {
  makerspaceId: number; value: Record<string, number>; onChange: (next: Record<string, number>) => void;
}) {
  const dimensions = useGroupingDimensions(makerspaceId);
  const live = (dimensions.data?.dimensions ?? []).filter((dimension) => !dimension.archived && dimension.values.some((item) => !item.archived));
  if (!live.length) return null;
  return <fieldset className="grid gap-2 sm:col-span-full">
    <legend className="text-sm font-semibold text-ink">{t`Preset groupings`}</legend>
    <div className="grid gap-2 sm:grid-cols-3">
      {live.map((dimension) => <Field key={dimension.id} label={dimension.name}>
        <select className="desk-input max-w-full" value={value[String(dimension.id)] ?? ""} onChange={(event) => {
          const { [String(dimension.id)]: _removed, ...rest } = value;
          onChange(event.target.value ? { ...rest, [String(dimension.id)]: Number(event.target.value) } : rest);
        }}>
          <option value="">{t`Joiner chooses`}</option>
          {optionsFor(dimension).map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </Field>)}
    </div>
  </fieldset>;
}

function optionsFor(dimension: GroupingDimension) {
  return dimension.values.filter((item) => !item.archived).map((item) => ({ id: item.id, label: item.path || item.name }));
}

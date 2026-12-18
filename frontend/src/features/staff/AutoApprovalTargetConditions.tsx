import { t } from "@lingui/core/macro";

import { UnitPicker } from "./units/UnitPicker";
import { useSmartGroups } from "./groupings/groupingsApi";
import type { AutoApprovalCondition } from "../members/membershipAdmissionApi";

const setCondition = (list: AutoApprovalCondition[], next: AutoApprovalCondition, on: boolean) =>
  on ? [...list.filter((item) => item.type !== next.type), next] : list.filter((item) => item.type !== next.type);

/** Decision 975, the two conditions that name a target: "already a member of smart group X" (a rejoin) and "chose unit X
 * or one beneath it". Each shows only while its own switch is on, and the list keeps at most one of each kind. */
export function AutoApprovalTargetConditions({ makerspaceId, features, conditions, onChange }: {
  makerspaceId: number; features: string[]; conditions: AutoApprovalCondition[]; onChange: (next: AutoApprovalCondition[]) => void;
}) {
  const groupingsOn = features.includes("membership.groupings");
  const unitsOn = features.includes("membership.units");
  const smart = useSmartGroups(makerspaceId, groupingsOn);
  if (!groupingsOn && !unitsOn) return null;
  const group = conditions.find((item) => item.type === "smart_group");
  const unit = conditions.find((item) => item.type === "unit");
  const groups = (smart.data ?? []).filter((item) => !item.archived);
  return <div className="grid gap-3 @md:grid-cols-2">
    {groupingsOn ? <label className="grid gap-1 text-sm text-ink">{t`Already a member of the smart group`}
      <select className="desk-input max-w-full" value={group?.smart_group_id ?? ""}
        onChange={(event) => onChange(setCondition(conditions, { type: "smart_group", smart_group_id: Number(event.target.value) }, Boolean(event.target.value)))}>
        <option value="">{t`Not required`}</option>
        {groups.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label> : null}
    {unitsOn ? <UnitPicker makerspaceId={makerspaceId} value={unit?.unit_id ?? null} label={t`Chose this unit (or one beneath it)`}
      noneLabel={t`Not required`}
      onChange={(unitId) => onChange(setCondition(conditions, { type: "unit", unit_id: unitId ?? 0 }, unitId !== null))} /> : null}
  </div>;
}

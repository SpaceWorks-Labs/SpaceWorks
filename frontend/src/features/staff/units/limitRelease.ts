import { ph, plural, t } from "@lingui/core/macro";

import { formatList } from "../../../lib/format";
import type { ModulesResponse } from "../ModuleSettingsRows";
import { useStaffGet } from "../panels/shared";

export const UNITS_SWITCH = "membership.units";
export const UNIT_SCOPED_STAFF_SWITCH = "membership.unit_scoped_staff";
export const GROUPINGS_SWITCH = "membership.groupings";
export const GROUPING_SCOPED_STAFF_SWITCH = "membership.grouping_scoped_staff";

export type LimitKind = "units" | "groupings";
/** Who each kind of limit confines now, by name. */
export type LimitedStaff = Record<LimitKind, string[]>;
/** A limit applies only while both of its switches are on (and Membership is). */
export const LIMIT_SWITCHES: Record<LimitKind, readonly string[]> = {
  units: [UNITS_SWITCH, UNIT_SCOPED_STAFF_SWITCH], groupings: [GROUPINGS_SWITCH, GROUPING_SCOPED_STAFF_SWITCH],
};

export const useLimitedStaff = (makerspaceId: number, enabled: boolean) =>
  useStaffGet<ModulesResponse>(["modules", makerspaceId], `/admin/makerspace/${makerspaceId}/modules`, enabled).data?.limited_staff;

/** What switching a limit off does, for every question that asks about it (decision 2200): how many staff see more, and who. */
export function limitReleaseText(kinds: readonly LimitKind[], limited?: LimitedStaff): string {
  return kinds.map(kind => {
    const names = limited?.[kind];
    if (!names) return kind === "units" ? t`Any staff limited to a unit will see the personal details of every member.`
      : t`Any staff limited to a grouping will see the personal details of every member.`;
    const effect = kind === "units" ? plural(ph({ count: names.length }), {
      0: "No staff member is limited to a unit now.",
      one: "# staff member limited to a unit will see the personal details of every member.",
      other: "# staff members limited to a unit will see the personal details of every member.",
    }) : plural(ph({ count: names.length }), {
      0: "No staff member is limited to a grouping now.",
      one: "# staff member limited to a grouping will see the personal details of every member.",
      other: "# staff members limited to a grouping will see the personal details of every member.",
    });
    return names.length ? `${effect} ${t`Who gains access: ${ph({ names: formatList(names) })}.`}` : effect;
  }).join(" ");
}

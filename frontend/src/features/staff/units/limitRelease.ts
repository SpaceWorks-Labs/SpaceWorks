import { ph, plural, t } from "@lingui/core/macro";
import type { QueryClient } from "@tanstack/react-query";

import { formatList } from "../../../lib/format";
import type { ModulesResponse } from "../ModuleSettingsRows";
import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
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

/** Who is limited at this moment: every question about lifting a limit asks the server first (screens-04-r3 F3). */
export const freshLimitedStaff = async (client: QueryClient, makerspaceId: number) => (await client.fetchQuery({ queryKey: ["modules", makerspaceId],
  staleTime: 0, queryFn: () => staffRequest<ModulesResponse>(`/admin/makerspace/${makerspaceId}/modules`, { cache: "no-store" }) })).limited_staff;

/** The names a person agreed to, or `true` when none could be shown; the server refuses when others gain access than these. */
export type LimitAgreement = Partial<LimitedStaff> | true;
export const agreeTo = (kinds: readonly LimitKind[], limited?: LimitedStaff): LimitAgreement =>
  limited ? Object.fromEntries(kinds.map(kind => [kind, limited[kind]])) : true;
export const agreementBody = (agreed?: LimitAgreement) => !agreed ? {}
  : { confirm_staff_limits: true, ...(agreed === true ? {} : { staff_limits_shown: agreed }) };

/** The refusal that asks for this agreement; `staff_limits` holds who gains access now. */
export const liftsStaffLimits = (error: unknown): error is StructuredApiError =>
  error instanceof StructuredApiError && error.code === "staff_limits_confirmation_required";
export const agreementIn = (error: StructuredApiError) => (error.body as { staff_limits?: Partial<LimitedStaff> }).staff_limits ?? true;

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

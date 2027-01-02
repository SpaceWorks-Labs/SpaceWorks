import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { plural } from "@lingui/core/macro";

import { memberRequest, staffRequest, StructuredApiError } from "../../../lib/api";
import type { AuditLog } from "../../../generated/api";

// Hand-written mirrors of the decision-960 staff routes (`apps/groupings/views_*.py`, `apps/audit/views_activity.py`).
// Swap for `src/generated/api.ts` types once the integrator regenerates the schema. Every groupings route answers a
// typed 404 while `membership.groupings` is off.

export type GroupingValue = { id: number; dimension_id: number; parent_id: number | null; name: string; slug: string;
  path: string; sort_order: number; archived: boolean };
export type GroupingDimension = { id: number; name: string; slug: string; kind: "list" | "tree"; ask_on_join: boolean;
  required_on_join: boolean; sort_order: number; archived: boolean; values: GroupingValue[] };
export type GroupingDimensionList = { dimensions: GroupingDimension[]; scoped_dimension_ids: number[] };
export type SmartCondition =
  | { all: SmartCondition[] } | { any: SmartCondition[] } | { not: SmartCondition }
  | { field: string; op: string; value?: unknown; key?: string; dimension?: number };
export type SmartGroup = { id: number; name: string; description: string; definition: SmartCondition; archived: boolean;
  created_at: string; updated_at: string };
/** A join-form question a rule can match, in the words of the form. */
export type SmartQuestion = { id: string; label: string; options: { value: string; label: string }[] };
/** A value the signed-in member holds in a dimension the space asks on the join form (read-only). */
export type MyGrouping = { dimension_id: number; dimension: string; value_id: number; value: string };
export type ActivityRow = { id: number; actor: number | null; actor_display: string | null; action: string; action_label: string;
  created_at: string; member_id: number | null; member_user_id: number | null; target_link: { label: string; path: string } | null; meta: Record<string, unknown> } & Pick<AuditLog, "actor_not_carried">;
export type ActivityPage = { count: number; next: string | null; previous: string | null; results: ActivityRow[] };
export type ActivityFilters = { actor: string; area: string; member: string; start: string; end: string };

const space = (id: number) => `/admin/makerspaces/${id}`;
const json = (method: string, body: unknown) => ({ method, body: JSON.stringify(body) });

/** One prefix per space so any grouping change refreshes every grouping view of that space. */
export const groupingKeys = {
  all: (id: number) => ["groupings", id] as const,
  dimensions: (id: number) => ["groupings", id, "dimensions"] as const,
  smart: (id: number) => ["groupings", id, "smart"] as const,
  staffScope: (id: number, membershipId: number) => ["groupings", id, "staff-scope", membershipId] as const,
  member: (id: number, membershipId: number) => ["groupings", id, "member", membershipId] as const,
  activity: (id: number, page: number, filters: ActivityFilters) => ["activity", id, page, filters] as const,
};

export const groupingsApi = {
  staffScope: (id: number, membershipId: number) =>
    staffRequest<{ membership_id: number; value_ids: number[] }>(`${space(id)}/staff/${membershipId}/grouping-scope`),
  setStaffScope: (id: number, membershipId: number, valueIds: number[]) =>
    staffRequest<{ membership_id: number; value_ids: number[] }>(`${space(id)}/staff/${membershipId}/grouping-scope`, json("PUT", { value_ids: valueIds })),
  myGroupings: (id: number) => memberRequest<MyGrouping[]>(`/member/makerspaces/${id}/my-groupings`),
  dimensions: (id: number, archived = false) => staffRequest<GroupingDimensionList>(`${space(id)}/grouping-dimensions${archived ? "?archived=1" : ""}`),
  createDimension: (id: number, input: { name: string; kind: "list" | "tree"; ask_on_join: boolean; required_on_join: boolean }) =>
    staffRequest<GroupingDimension>(`${space(id)}/grouping-dimensions`, json("POST", input)),
  updateDimension: (id: number, dimensionId: number, input: Partial<Pick<GroupingDimension, "name" | "ask_on_join" | "required_on_join">>) =>
    staffRequest<GroupingDimension>(`${space(id)}/grouping-dimensions/${dimensionId}`, json("PATCH", input)),
  archiveDimension: (id: number, dimensionId: number) =>
    staffRequest<GroupingDimension>(`${space(id)}/grouping-dimensions/${dimensionId}/archive`, { method: "POST" }),
  createValue: (id: number, dimensionId: number, input: { name: string; parent_id?: number | null }) =>
    staffRequest<GroupingValue>(`${space(id)}/grouping-dimensions/${dimensionId}/values`, json("POST", input)),
  archiveValue: (id: number, valueId: number) =>
    staffRequest<GroupingValue>(`${space(id)}/grouping-values/${valueId}/archive`, { method: "POST" }),
  restoreDimension: (id: number, dimensionId: number) =>
    staffRequest<GroupingDimension>(`${space(id)}/grouping-dimensions/${dimensionId}/restore`, { method: "POST" }),
  restoreValue: (id: number, valueId: number) =>
    staffRequest<GroupingValue>(`${space(id)}/grouping-values/${valueId}/restore`, { method: "POST" }),
  restoreSmartGroup: (id: number, groupId: number) =>
    staffRequest<SmartGroup>(`${space(id)}/smart-groups/${groupId}/restore`, { method: "POST" }),
  smartGroups: (id: number, archived = false) => staffRequest<SmartGroup[]>(`${space(id)}/smart-groups${archived ? "?archived=1" : ""}`),
  smartQuestions: (id: number) => staffRequest<SmartQuestion[]>(`${space(id)}/smart-groups/questions`),
  createSmartGroup: (id: number, input: { name: string; description?: string; definition: SmartCondition }) =>
    staffRequest<SmartGroup>(`${space(id)}/smart-groups`, json("POST", input)),
  archiveSmartGroup: (id: number, groupId: number) =>
    staffRequest<SmartGroup>(`${space(id)}/smart-groups/${groupId}/archive`, { method: "POST" }),
  preview: (id: number, groupId: number) =>
    staffRequest<{ count: number; membership_ids: number[] }>(`${space(id)}/smart-groups/${groupId}/preview`),
  memberGroupings: (id: number, membershipId: number) =>
    staffRequest<{ membership_id: number; values: Record<string, GroupingValue> }>(`${space(id)}/memberships/${membershipId}/groupings`),
  setMemberGroupings: (id: number, membershipId: number, values: Record<string, number | null>) =>
    staffRequest<{ membership_id: number; values: Record<string, GroupingValue> }>(`${space(id)}/memberships/${membershipId}/groupings`, json("PUT", { values })),
  activity: (id: number, page: number, filters: ActivityFilters) => {
    const query = new URLSearchParams({ page: String(page) });
    for (const [key, value] of Object.entries(filters)) {
      if (!value) continue;
      if (key !== "start" && key !== "end") { query.set(key, value); continue; }
      const day = new Date(`${value}T00:00:00`);
      // The person picks the last day they want to see; the server's `end` is exclusive, so send the next midnight.
      if (key === "end") day.setDate(day.getDate() + 1);
      query.set(key, day.toISOString());
    }
    return staffRequest<ActivityPage>(`/admin/makerspace/${id}/activity?${query}`);
  },
};

export function useGroupingDimensions(makerspaceId: number, enabled = true) {
  return useQuery({ queryKey: groupingKeys.dimensions(makerspaceId), queryFn: () => groupingsApi.dimensions(makerspaceId),
    enabled: enabled && makerspaceId > 0, retry: false });
}

export function useSmartGroups(makerspaceId: number, enabled = true) {
  return useQuery({ queryKey: groupingKeys.smart(makerspaceId), queryFn: () => groupingsApi.smartGroups(makerspaceId),
    enabled: enabled && makerspaceId > 0, retry: false });
}

/** Read with the smart groups' own permission, so a member manager sees the wording without reading the settings. */
export function useSmartQuestions(makerspaceId: number) {
  return useQuery({ queryKey: [...groupingKeys.smart(makerspaceId), "questions"], queryFn: () => groupingsApi.smartQuestions(makerspaceId),
    enabled: makerspaceId > 0, retry: false });
}

export function useActivity(makerspaceId: number, page: number, filters: ActivityFilters) {
  return useQuery({ queryKey: groupingKeys.activity(makerspaceId, page, filters), queryFn: () => groupingsApi.activity(makerspaceId, page, filters),
    enabled: makerspaceId > 0, placeholderData: keepPreviousData });
}

/** The server's own (translated) message for a typed refusal. `smart_group_in_use` (409, FLOW-MEMBER) also names how many plans block the archive. */
export function groupingErrorText(error: unknown): string {
  if (error instanceof StructuredApiError && error.status === 409 && error.code === "smart_group_in_use") {
    const ids = error.body.plan_ids;
    const count = Array.isArray(ids) ? ids.length : 0;
    if (count > 0) return plural(count, { one: "# membership plan renews by this group, and an archived group would stop its renewals. Clear the group on that plan under Membership plans, then archive it.", other: "# membership plans renew by this group, and an archived group would stop every one of those renewals. Clear the group on those plans under Membership plans, then archive it." });
  }
  return error instanceof Error ? error.message : "";
}

import { useQuery } from "@tanstack/react-query";

import { staffRequest } from "../../../lib/api";

// Hand-written mirror of the decision-977 routes (`apps/groupings/eligibility_views.py`); swap for generated types
// once the integrator regenerates the schema.
export type EligibilityRule = { audience: string; plan_ids?: number[]; unit_ids?: number[]; organisation_ids?: number[];
  certification_type_ids?: number[]; smart_group_id?: number; min_age?: number; guardian_consent?: boolean;
  good_standing?: boolean; member_priority_days?: number };
export type EligibilityArea = { area: string; legacy_audience: string; default: EligibilityRule | null;
  item_prefix: string | null; /** `item_name` is null once the item is gone; an older server leaves it out. */
  overrides: { item_key: string; item_name?: string | null; rule: EligibilityRule }[] };
export type EligibilityChoice = { id: number; name: string };
export type EligibilityChoices = { plans: EligibilityChoice[]; units: EligibilityChoice[]; smart_groups: EligibilityChoice[];
  organisations: EligibilityChoice[]; certifications: EligibilityChoice[] };
export type EligibilitySettings = { areas: EligibilityArea[]; audiences: string[]; choices?: EligibilityChoices };

export const eligibilityKeys = { all: (id: number) => ["eligibility", id] as const };

export const eligibilityApi = {
  get: (id: number) => staffRequest<EligibilitySettings>(`/admin/makerspaces/${id}/eligibility`),
  set: (id: number, area: string, rule: EligibilityRule | null, itemKey = "") =>
    staffRequest<EligibilitySettings>(`/admin/makerspaces/${id}/eligibility/${area}`,
      { method: "PUT", body: JSON.stringify({ item_key: itemKey, rule }) }),
};

export function useEligibility(makerspaceId: number) {
  return useQuery({ queryKey: eligibilityKeys.all(makerspaceId), queryFn: () => eligibilityApi.get(makerspaceId),
    enabled: makerspaceId > 0, retry: false });
}

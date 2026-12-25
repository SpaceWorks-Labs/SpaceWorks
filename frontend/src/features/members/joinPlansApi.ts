import { useQuery } from "@tanstack/react-query";

import { isSurfaceOff } from "../../lib/api/errors";
import { StructuredApiError, tenantPublicRequest } from "../../lib/api";
import type { JoinFieldModes, JoinFieldsInput, PublicAdmission } from "./membershipAdmissionApi";

// Mirrors `makerspaces/serializers_membership_l4.PublicPlanSerializer` and the invite check.
export type PublicPlan = {
  id: number; slug: string; name: string; description: string; plan_type: string; interval: string;
  custom_days: number | null; fixed_end_date: string | null; amount: string; renewal_price: string; currency: string;
  joining_fee: string | null; join_mode: "open" | "approval" | "invite_only" | "vouch" | "closed"; sort_order: number;
  /** Decision 975: the join order that applies to this plan (the plan's override, else the space's). */
  join_order?: PublicAdmission["join_order"];
  /** X9: the plan's own application form (staff-only questions removed); null = the space form. */
  application_schema?: PublicAdmission["application_schema"] | null;
  /** Parity O-B2: photo / phone / state on this plan's join form. */
  join_fields?: JoinFieldModes;
};
export type InviteCheck = { valid: boolean; plan_id: number | null; plan_name: string; label: string;
  /** The invite's plan with its price, fee and period, also when the space does not list it. */
  plan?: PublicPlan | null };
/** Decision 960: a grouping dimension the join form asks, with its live values. */
export type JoinGrouping = { id: number; name: string; kind: "list" | "tree"; required: boolean;
  values: { id: number; name: string; parent_id: number | null }[] };
export type JoinExtras = { plan_id?: number; /** Decision 960: {dimension id: value id}. */ grouping_values?: Record<string, number>; invite_code?: string; /** Parity O-B1: the chosen unit's code. */ unit_code?: string;
  /** Parity O-B2: the join form's photo, phone and state. */ join_fields?: JoinFieldsInput };

/** Listed plans (X5/X8); a 404 means `membership.public_plans` is off, so there is no choice. */
export function usePublicPlans(slug: string) {
  return useQuery({ queryKey: ["public", slug, "membership-plans"], enabled: Boolean(slug), retry: false,
    queryFn: () => tenantPublicRequest<PublicPlan[]>(slug, `/public/${encodeURIComponent(slug)}/membership-plans`).catch(error => {
      if (error instanceof StructuredApiError && error.status === 404
        && (error.code === "not_found" || !error.code || isSurfaceOff(error))) return [];
      throw error;
    }) });
}

/** X11: whether a shared invite code still works. Checking never uses it up. */
export function useInviteLink(slug: string, code: string) {
  return useQuery({ queryKey: ["public", slug, "membership-invite", code], enabled: Boolean(slug && code), retry: false,
    queryFn: () => tenantPublicRequest<InviteCheck>(slug, `/public/${encodeURIComponent(slug)}/membership-invites/${encodeURIComponent(code)}`)
      .catch(error => {
        if (error instanceof StructuredApiError && error.status === 404
        && (error.code === "not_found" || !error.code || isSurfaceOff(error))) return { valid: false, plan_id: null, plan_name: "", label: "" };
        throw error;
      }) });
}

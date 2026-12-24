import { ph, t } from "@lingui/core/macro";
import { StructuredApiError, staffRequest } from "../../lib/api";

// Hand-written mirrors of `apps/admin_api/serializers_membership_plans.py`. Regenerate
// `src/generated/api.ts` once the backend schema snapshot is refreshed and swap these out.
export type PlanInterval = "monthly" | "yearly" | "custom_days";
export type PlanType = "rolling" | "financial_year" | "fixed_end" | "lifetime";
// FEAT-RENEWAL: how a plan is paid, and the plan a renewal moves into (every given condition must hold).
export type PaymentMode = "free" | "online_or_hand" | "hand_only";
export type RenewInto = { target_plan_id: number; age_at_least?: number; after_years?: number };

/** Built when shown (not at import), so the labels follow the active language. */
export const planIntervals = (): [PlanInterval, string][] => [
  ["monthly", t`Monthly`],
  ["yearly", t`Yearly`],
  ["custom_days", t`Custom number of days`],
];

export type MembershipPlan = {
  id: number;
  name: string;
  interval: PlanInterval;
  custom_days: number | null;
  amount: string;
  currency: string;
  is_active: boolean;
  auto_renew?: boolean;
  renewal_open_days?: number;
  renewal_grace_days?: number;
  renewal_retries?: number;
  reminder_days_before?: number[];
  reminder_days_after?: number[];
  // Release 2 (G16, X5, X6, X8, X9). Null overrides inherit the space default.
  plan_type?: PlanType;
  fixed_end_date?: string | null;
  renewal_amount?: string | null;
  renewal_price?: string;
  joining_fee?: string | null;
  rejoin_rule?: "never" | "once" | "each_join" | "after_lapse" | null;
  rejoin_after_days?: number | null;
  payment_timing?: "after_activation" | "before_activation" | null;
  join_mode?: "open" | "approval" | "invite_only" | "vouch" | "closed" | null;
  late_renewal?: "backdate" | "payment_day";
  /** Decision 2298: approved applicants of a closed plan who have not paid; write `cancel_unpaid_admissions`. */
  unpaid_admissions?: number;
  cancel_unpaid_admissions?: boolean;
  slug?: string;
  description?: string;
  sort_order?: number;
  is_public?: boolean;
  archived_at?: string | null;
  // Decision 221(d): hours per term used before pricing (0..8784, default 0).
  included_booking_hours?: number;
  included_machine_hours?: number;
  // Parity O-B3: the plan's own SAC (4-8 digits; blank = the space-wide code), used while `billing.plan_sac` is on.
  sac_code?: string;
  // Parity O-B2: what the join form collects besides its questions (`membership.join_photo`, `membership.join_contact_fields`).
  join_photo?: "off" | "optional" | "required";
  join_phone?: "hidden" | "optional" | "required";
  join_state?: "hidden" | "optional" | "required";
  payment_mode?: PaymentMode;
  payment_instructions?: string;
  renewal_requires_approval?: boolean;
  renewal_reask_answers?: boolean;
  renewal_reask_photo?: boolean;
  renewal_extra_grace_days?: number;
  renew_into?: RenewInto | null;
  renewal_smart_group?: number | null;
  created_at: string;
  updated_at: string;
};

export type MembershipPlanInput = Omit<MembershipPlan, "id" | "created_at" | "updated_at" | "renewal_price" | "archived_at">;

export type MembershipTerm = {
  id: number;
  membership: number;
  plan: number;
  plan_name: string;
  starts_at: string;
  ends_at: string;
  status: "active" | "expired" | "cancelled";
  renewal_payment: number | null;
  created_by: number | null;
  created_at: string;
  // Release 2 (X6, X7): what the term was sold for, its kind and derived standing.
  kind?: "new" | "renewal" | "reinstatement";
  price?: string | null;
  joining_fee?: string;
  currency?: string;
  plan_type?: PlanType;
  standing?: string;
  is_lifetime?: boolean;
  renewal_credit_review?: RenewalCreditReview | null;
};

export type RenewalCreditReview = {
  requested_at: string;
  candidates: { id: number; amount: string; currency: string; applied_at: string }[];
  can_resolve: boolean;
};

export type RenewalCreditDecision = { credit_ids: number[]; currency?: string };

export type InvitationRequest = {
  id: number;
  name: string;
  email: string;
  phone: string;
  message: string;
  status: "pending" | "invited" | "declined";
  handled_by: number | null;
  handled_at: string | null;
  created_at: string;
};

export const membershipPlanKeys = {
  plans: (makerspaceId: number) => ["membership-plans", makerspaceId] as const,
  terms: (membershipId: number) => ["membership-terms", membershipId] as const,
  invitationRequests: (makerspaceId: number) => ["invitation-requests", makerspaceId] as const,
};

export function listPlans(makerspaceId: number) {
  return staffRequest<MembershipPlan[]>(`/admin/makerspaces/${makerspaceId}/membership-plans`);
}

export function createPlan(makerspaceId: number, input: MembershipPlanInput) {
  return staffRequest<MembershipPlan>(`/admin/makerspaces/${makerspaceId}/membership-plans`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function updatePlan(planId: number, input: Partial<MembershipPlanInput>) {
  return staffRequest<MembershipPlan>(`/admin/membership-plans/${planId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export function setPlanArchived(planId: number, archived: boolean) {
  return staffRequest<MembershipPlan>(`/admin/membership-plans/${planId}/archive`, { method: archived ? "POST" : "DELETE" });
}

export function listTerms(membershipId: number) {
  return staffRequest<MembershipTerm[]>(`/admin/memberships/${membershipId}/terms`);
}

export function startTerm(membershipId: number, planId: number) {
  return staffRequest<MembershipTerm>(`/admin/memberships/${membershipId}/terms`, {
    method: "POST",
    body: JSON.stringify({ plan_id: planId }),
  });
}

export function cancelTerm(termId: number) {
  return staffRequest<MembershipTerm>(`/admin/membership-terms/${termId}/cancel`, { method: "POST" });
}

export function resolveRenewalCreditReview(termId: number, decision: RenewalCreditDecision) {
  return staffRequest<MembershipTerm>(`/admin/membership-terms/${termId}/cancel`, {
    method: "POST",
    body: JSON.stringify({ credit_review: decision }),
  });
}

/** Staff approve a renewal the plan holds for approval; the next renewal sweep opens the successor term. */
export function approveRenewal(termId: number) {
  return staffRequest<MembershipTerm>(`/admin/membership-terms/${termId}/approve-renewal`, { method: "POST" });
}

export type InvitationRequestPage = { count: number; pending_count: number; results: InvitationRequest[] };

export function listInvitationRequests(makerspaceId: number, page = 1) {
  return staffRequest<InvitationRequestPage>(
    `/admin/makerspaces/${makerspaceId}/invitation-requests${page > 1 ? `?page=${page}` : ""}`);
}

export function inviteFromRequest(requestId: number, roleId: number) {
  return staffRequest<InvitationRequest>(`/admin/invitation-requests/${requestId}/invite`, {
    method: "POST",
    body: JSON.stringify({ role_id: roleId }),
  });
}

export function declineInvitationRequest(requestId: number) {
  return staffRequest<InvitationRequest>(`/admin/invitation-requests/${requestId}/decline`, {
    method: "POST",
  });
}

export function planIntervalLabel(plan: Pick<MembershipPlan, "interval" | "custom_days">) {
  if (plan.interval === "custom_days") return t`Every ${ph({ customDays: plan.custom_days ?? "?" })} days`;
  return planIntervals().find(([value]) => value === plan.interval)?.[1] ?? plan.interval;
}

/** DRF field errors arrive as `{field: ["msg"]}`; flatten them so one line shows every problem. */
export function planErrorText(error: unknown, fallback: string) {
  if (error instanceof StructuredApiError) return error.message || fallback;
  return error instanceof Error ? error.message : fallback;
}

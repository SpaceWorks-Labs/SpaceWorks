import type { CustomAnswerSnapshot, CustomAnswers, CustomFormSchema } from "../forms/customFormTypes";
import { memberRequest, staffRequest, tenantPublicRequest } from "../../lib/api";

export type JoinMode = "open" | "approval" | "invite_only" | "vouch" | "closed";
export type PaymentTiming = "after_activation" | "before_activation";
/** Decision 975: when the form is asked, independent of the join mode. */
export type JoinOrder = "request_first" | "form_first" | "direct";
/** Decision 975: one typed auto-approval condition; the server keeps an allow-list (see `AUTO_APPROVAL_KINDS`). */
export type AutoApprovalCondition = { type: string; min?: number; max?: number; smart_group_id?: number; unit_id?: number };
export type AdmissionRecipe = "free_open" | "free_vouch" | "paid_approval" | "paid_invite_only" | "closed";
export type AdmissionSettings = {
  join_mode: JoinMode;
  vouches_required: number;
  voucher_min_tenure_days: number;
  voucher_pending_limit: number;
  vouch_expiry_days: number;
  vouch_replaces_approval: boolean;
  payment_timing: PaymentTiming;
  // At runtime this may also be a v2 form (`FormSchemaV2`); `CustomFormFields`/`CustomFormBuilder` route on its shape.
  application_schema: CustomFormSchema;
  default_plan: number | null;
  joining_fee: string;
  joining_fee_currency: string;
  rejoin_dues_rule: "never" | "once" | "each_join" | "after_lapse";
  request_expiry_days: number;
  // Release 2 (L4): lapse days, member-number pattern (X12), consent ledger (X10).
  rejoin_after_days?: number | null;
  member_number_pattern?: string;
  privacy_notice_version?: string;
  consent_purposes?: { key: string; label: string; description: string }[];
  // Decision 975: join order (needs membership.join_order), days to finish the form, auto-approval (membership.auto_approval).
  join_order?: JoinOrder;
  form_due_days?: number;
  auto_approve?: boolean;
  auto_approval_conditions?: AutoApprovalCondition[];
};
export type PublicAdmission = Pick<AdmissionSettings, "join_mode" | "vouches_required" | "payment_timing" | "application_schema" | "joining_fee"> & {
  /** `join_mode` is the default plan's joining rule: it applies to someone who picks no plan. */
  default_plan: { id: number; name: string; amount: string; currency: string; join_mode?: JoinMode;
    plan_type?: string; interval?: string; custom_days?: number | null; fixed_end_date?: string | null } | null;
  /** `joining_fee` is what a new member pays on the default plan: the plan's own fee, else the space's. */
  joining_fee_currency?: string;
  /** Parity O-B2: what the default plan's join form collects besides its questions. */
  join_fields?: JoinFieldModes;
  /** Decision 975: when the form is asked, and whether the space takes applications at all (false: invite-only or closed). */
  join_order?: JoinOrder;
  invite_only?: boolean;
  accepts_applications?: boolean;
  /** The space or one of its plans joins by member vouches. */
  vouching?: boolean;
  /** Decision 960: the grouping dimensions the join form asks (empty while `membership.groupings` is off). */
  groupings?: import("./joinPlansApi").JoinGrouping[];
};
/** Parity O-B2: a plan's join-form extras; every value is off/hidden while the space's switches are off. */
export type JoinFieldMode = "hidden" | "optional" | "required";
export type JoinFieldModes = { photo: "off" | "optional" | "required"; phone: JoinFieldMode; state: JoinFieldMode };
/** Sent as `join_fields` on a join request or a resubmission; a photo is uploaded first (see `joinPhotoPresign`). */
export type JoinFieldsInput = { phone?: string; state_code?: string; photo?: { object_key: string; content_type: string; consent: true; consent_version?: string; consent_locale?: string } };
export type AdmissionPayment = { id: number; status: string; amount: string; currency: string; online_payment_available?: boolean };
export type AdmissionVouch = { voucher_id: number; voucher_name: string; created_at: string; expires_at: string };
export type AdmissionRequest = {
  /** Decision 2298: the time to pay has passed on a closed plan. */
  payment_lapsed?: boolean;
  /** Decision 2314: the last moment to pay while the plan is closed. */
  pay_by?: string | null;
  /** The whole space stopped taking members, so nothing may be paid. */
  space_closed?: boolean;
  /** A bank debit was started and has not cleared or failed yet. */
  bank_payment_pending?: boolean;
  payment_being_checked?: boolean;
  /** The space's time zone, for dates it sets. */
  time_zone?: string;
  /** Who is to refund a payment that bought no membership. */
  refund_from?: string | null;
  id: number;
  state: string;
  application_answers?: CustomAnswerSnapshot | null;
  vouches?: AdmissionVouch[];
  /** The code the applicant gives a member who vouches. */
  vouch_code?: string;
  admission_payment?: AdmissionPayment | null;
  expires_at?: string | null;
  // Parity O-B2: "ask for changes". The note is the reviewer's, shown to the applicant.
  changes_note?: string;
  changes_requested_at?: string | null;
  changes_rounds?: number;
  /** While `changes_requested`: the form this application was made with (staff-only questions removed). */
  edit_schema?: CustomFormSchema;
  /** While `changes_requested`: the plan's join-form extras. */
  join_fields?: JoinFieldModes | null;
  // Decision 975: request-first deadline, completion time and the staff hold (the note is shown to the applicant).
  form_due_at?: string | null;
  form_completed_at?: string | null;
  hold_note?: string;
  hold_until?: string | null;
};
/** Decision 975: the form owed after acceptance (`member-admission-form`). */
export type AdmissionForm = {
  request_id: number; state: string; schema: CustomFormSchema; answers: CustomAnswerSnapshot | null;
  form_due_at: string | null; form_completed_at: string | null; editable: boolean;
};
export type PhotoPresign = { object_key: string; content_type: string; url: string; fields?: Record<string, string>; method?: string; headers?: Record<string, string> };

export const admissionKeys = {
  settings: (id: number) => ["membership-admission", id] as const,
  public: (slug: string) => ["member", slug, "admission-settings"] as const,
  own: (id: number) => ["member", id, "admission"] as const,
  form: (id: number) => ["member", id, "admission", "form"] as const,
};
export const publicAdmission = (slug: string) => tenantPublicRequest<PublicAdmission>(slug, `/public/${slug}/membership-admission`);
export const admissionSettings = (id: number) => staffRequest<AdmissionSettings>(`/admin/makerspaces/${id}/membership-admission`);
export const saveAdmissionSettings = (id: number, input: Partial<AdmissionSettings> & { recipe?: AdmissionRecipe }) =>
  staffRequest<AdmissionSettings>(`/admin/makerspaces/${id}/membership-admission`, { method: "PATCH", body: JSON.stringify(input) });
export const ownAdmission = (id: number) => memberRequest<AdmissionRequest | null>(`/member/makerspaces/${id}/admission`);
export const cancelAdmission = (id: number, requestId: number) => memberRequest<AdmissionRequest>(`/member/makerspaces/${id}/admission/${requestId}/cancel`, { method: "POST" });
/** Decision 2127: the first press names who the code belongs to; only `confirm` records the vouch. */
export const applicantByCode = (id: number, code: string) => memberRequest<{ display_name: string; applied_at: string }>(`/member/makerspaces/${id}/admission/${encodeURIComponent(code)}/vouch`, { method: "POST" });
export const vouchForAdmission = (id: number, code: string) => memberRequest<Pick<AdmissionRequest, "id" | "state">>(`/member/makerspaces/${id}/admission/${encodeURIComponent(code)}/vouch`, { method: "POST", body: JSON.stringify({ confirm: true }) });
/** Parity O-B2: edit and resubmit an application that was sent back (once). Fields left out keep what is on file. */
export const resubmitAdmission = (requestId: number, input: { application_answers?: CustomAnswers; join_fields?: JoinFieldsInput }) =>
  memberRequest<AdmissionRequest>(`/memberships/requests/${requestId}`, { method: "PATCH", body: JSON.stringify(input) });
/** Decision 975 (request-first): read the form owed after acceptance, and complete it. */
export const admissionForm = (id: number) => memberRequest<AdmissionForm>(`/member/makerspaces/${id}/admission/form`);
export const completeAdmissionForm = (id: number, application_answers: CustomAnswers) =>
  memberRequest<AdmissionRequest>(`/member/makerspaces/${id}/admission/form`, { method: "PUT", body: JSON.stringify({ application_answers }) });
/** Decision 975 staff: put a pending join request on hold (optional expiry) and resume it. */
export const holdJoinRequest = (id: number, requestId: number, input: { note: string; until?: string | null }) =>
  staffRequest<unknown>(`/admin/makerspaces/${id}/join-requests/${requestId}/hold`, { method: "POST", body: JSON.stringify(input) });
export const unholdJoinRequest = (id: number, requestId: number) =>
  staffRequest<unknown>(`/admin/makerspaces/${id}/join-requests/${requestId}/unhold`, { method: "POST" });
/** Parity O-B2: a staging-only upload URL for the join-form photo. */
export const joinPhotoPresign = (id: number, contentType: string, planId?: number | null, size?: number) =>
  memberRequest<PhotoPresign>(`/member/makerspaces/${id}/admission/photo`, { method: "POST", body: JSON.stringify({ content_type: contentType, size, ...(planId ? { plan_id: planId } : {}) }) });

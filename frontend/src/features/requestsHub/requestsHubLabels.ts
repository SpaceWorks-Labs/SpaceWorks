import { t } from "@lingui/core/macro";
import type { Tone } from "../../components/ui/types";

/** Plain names for the hub's type keys (backend/apps/operations/requests_hub/sources_*.py). */
const TYPE_LABELS = (): Record<string, string> => ({
  loan_request: t`Borrow request`, loan_handout: t`Ready to hand out`, loan_return: t`Out on loan`,
  membership_application: t`Membership application`, invitation_request: t`Request to join`,
  erasure_request: t`Request to delete personal data`, volunteer_hours: t`Volunteer hours`, lost_found_claim: t`Lost-and-found claim`, quiz_grading: t`Test to grade`, card_design: t`Card design to approve`, card_photo: t`Card photo to approve`,
  event_registration: t`Event registration`, event_collaboration: t`Event collaboration invitation`,
  reimbursement_request: t`Travel support request`, reimbursement_claim: t`Travel support claim`,
  booking: t`Booking`, machine_job: t`Machine job`, job_collection: t`Job ready to collect`, repair: t`Repair`,
  stocktake: t`Stocktake to approve`, refund_case: t`Refund`, shop_order: t`Shop order`,
  event_application: t`Event application`, role_application: t`Volunteer or mentor application`, paid_claim: t`"I've paid" claim`,
  settlement_confirmation: t`Payment to confirm`, event_payout: t`Event payout`,
  incident_triage: t`Incident to triage`, to_buy_proposal: t`To-buy proposal`, work_order: t`Work order`,
});

/** Plural names for the type filter chips. */
const TYPE_PLURALS = (): Record<string, string> => ({
  loan_request: t`Borrow requests`, loan_handout: t`To hand out`, loan_return: t`Out on loan`,
  membership_application: t`Membership applications`, invitation_request: t`Requests to join`,
  erasure_request: t`Data deletion requests`, volunteer_hours: t`Volunteer hours`, lost_found_claim: t`Lost-and-found claims`, quiz_grading: t`Tests to grade`, card_design: t`Card designs`, card_photo: t`Card photos`,
  event_registration: t`Event registrations`, event_collaboration: t`Collaboration invitations`,
  reimbursement_request: t`Travel support requests`, reimbursement_claim: t`Travel support claims`,
  booking: t`Bookings`, machine_job: t`Machine jobs`, job_collection: t`Jobs to collect`, repair: t`Repairs`,
  stocktake: t`Stocktakes`, refund_case: t`Refunds`, shop_order: t`Shop orders`,
  event_application: t`Event applications`, role_application: t`Volunteer and mentor applications`, paid_claim: t`"I've paid" claims`,
  settlement_confirmation: t`Payments to confirm`, event_payout: t`Event payouts`,
  incident_triage: t`Incidents to triage`, to_buy_proposal: t`To-buy proposals`, work_order: t`Work orders`,
});

const STATUS_LABELS = (): Record<string, string> => ({
  pending_approval: t`Waiting for a decision`, pending: t`Waiting for a decision`, requested: t`Requested`,
  accepted: t`Accepted`, issued: t`On loan`, partially_returned: t`Partly returned`, awaiting_vouches: t`Waiting for vouches`,
  awaiting_payment: t`Waiting for payment`, waitlisted: t`On the waitlist`, invited: t`Invited`, submitted: t`Submitted`,
  under_review: t`Under review`, reported: t`Reported`, triaged: t`Triaged`, assigned: t`Assigned`,
  in_progress: t`In progress`, completed: t`Done, not collected`, open: t`Open`, approval_failed: t`Approval failed`,
  awaiting_confirmation: t`Waiting for a second check`, paid: t`Paid, to prepare`, unfulfilled: t`Paid, out of stock`,
  applied: t`Applied`,
});

const DECISION_LABELS = (): Record<string, string> => ({
  accept: t`Accept`, approve: t`Approve`, reject: t`Reject`, decline: t`Decline`,
});

const humanize = (key: string) => {
  const text = key.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export const typeLabel = (key: string) => TYPE_LABELS()[key] ?? humanize(key);
export const typePlural = (key: string) => TYPE_PLURALS()[key] ?? humanize(key);
export const statusLabel = (key: string) => STATUS_LABELS()[key] ?? humanize(key);
export const decisionLabel = (key: string) => DECISION_LABELS()[key] ?? humanize(key);

/** Tone never carries meaning alone: every pill also shows its status word. */
export function statusTone(status: string): Tone {
  if (["pending_approval", "pending", "requested", "submitted", "reported", "open", "awaiting_confirmation"].includes(status)) return "warn";
  if (status === "approval_failed") return "danger";
  if (["accepted", "completed", "issued"].includes(status)) return "accent";
  return "neutral";
}

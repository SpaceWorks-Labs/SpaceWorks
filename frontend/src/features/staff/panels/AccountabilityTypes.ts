import { t } from "@lingui/core/macro";

import type { AccountabilityTruncation } from "../../../generated/api";

export type Offender = {
  requester_id: number;
  /** Decision 2124: this person's active membership of the space; null for an account-only borrower. */
  membership_id?: number | null;
  username: string;
  access_status: string;
  restriction_reason: string;
  damaged: number;
  missing: number;
  total_issues: number;
  total_quantity: number;
};
export type Overdue = {
  type: "request" | "direct";
  reference_id: number;
  requester_username: string;
  /** DEEP-UX-3: the borrower's member 360; null for the shared account-less principal. */
  requester_id?: number | null;
  label: string;
  due_at: string;
  days_overdue: number;
};
export type Restriction = { requester_id: number; username: string; access_status: string; restriction_reason: string };
export type ProblemReportItem = { id: number; product_name: string; issued_quantity: number; tracking_mode: string };
export type ProblemReport = { id: number; requester_username: string; label: string; note: string; created_at: string; items: ProblemReportItem[] };
export type AnonymousAccountability = { damaged: number; missing: number; total_issues: number; total_quantity: number };
export type AccountabilityResponse = {
  repeat_offenders: Offender[];
  // Account-less loans all share one requester principal, so they are excluded from the
  // per-person ranking above and reported as a total instead. Rendering it is not
  // optional: without it the panel reads "No damage or loss on record" while account-less
  // incidents exist.
  anonymous_accountability?: AnonymousAccountability;
  overdue: Overdue[];
  restrictions: Restriction[];
  problem_reports: ProblemReport[];
  truncated: AccountabilityTruncation;
};
export type TriageOutcome = "no_issue" | "damaged" | "missing" | "needs_fix";

export const OUTCOME_OPTIONS: Array<{ value: TriageOutcome; label: string }> = [
  { value: "no_issue", label: t`No issue` },
  { value: "damaged", label: t`Damaged` },
  { value: "missing", label: t`Missing` },
  { value: "needs_fix", label: t`Needs fix` },
];

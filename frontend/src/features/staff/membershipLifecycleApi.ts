import { t } from "@lingui/core/macro";
import type { BulkDecideResult, ErasureBlocker, MemberImportPreview, StaffErasure } from "../../generated/api";
import { staffRequest } from "../../lib/api";
import type { Refine } from "../../lib/wireTypes";

// Hand-written mirrors of the release-2 L4 staff routes (`admin_api/urls_membership_lifecycle.py`).
// Swap for `src/generated/api.ts` types once the schema snapshot is regenerated at merge.

export type Standing = "upcoming" | "active" | "ending_soon" | "grace" | "ended" | "lapsed" | "cancelled" | "no_term";

export type WorklistRow = {
  id: number; name: string; email: string; member_number: string; pii_masked?: boolean;
  desk: { term_id: number; plan_id: number; plan_name: string; ends_at: string; grace_ends_at: string;
    standing: Standing; renewal_payment_status: string; reminded_today: boolean; renewal_approval_pending?: boolean };
};
export type RegisterRow = {
  /** Parity O-B2: the membership (bulk actions and per-row results key on it) and its unit code. */
  membership_id: number; unit?: string | null;
  member_number: string; name: string; email: string; plan: string; standing: Standing;
  term_ends_at: string | null; source: string; joined_at: string; pii_masked?: boolean;
};
/** Parity O-B2: one action over many register rows; every row reports its own outcome. */
export type RegisterBulkAction = "assign_title" | "move_unit" | "send_reminder" | "issue_cards" | "email_cards";
/** Either explicit ids or the register's filter (which must match at most 200 members); never both. */
export type RegisterBulkInput = { action: RegisterBulkAction; membership_ids?: number[]; filter?: Record<string, string>; title_id?: number; primary?: boolean; unit_id?: number | null };
export type RowResult = { id: number; ok: boolean; code: string };
export type MemberTitle = { id: number; name: string; colour: string; sort_order: number; archived_at: string | null };
export type TitleAssignment = { id: number; title: MemberTitle; is_primary: boolean; created_at: string };
export type InviteLink = {
  id: number; label: string; plan: number | null; plan_name: string; max_uses: number; uses: number;
  /** Parity O-B1: the unit the link preselects (`membership.units`). */
  unit?: number | null;
  /** Decision 975: `{ "<dimension id>": value id }` presets (`membership.groupings`). */
  grouping_values?: Record<string, number>;
  expires_at: string | null; revoked_at: string | null; live: boolean; created_at: string; code?: string;
};
export type MemberRecord = { state_code: string; gstin: string; staff_notes: string; source: string; member_number: string; pii_masked?: boolean };
export type TimelineEntry = { at: string; kind: string; text: string; plan: string; until: string | null; lifetime: boolean; reason: string };
export type ConsentRow = { id: number; purpose: string; notice_version: string; source: string; given_at: string; withdrawn_at: string | null };
type LaterErasureFields = "blockers" | "recorded_by" | "told_at";
/** `blockers`: what is still open here and stops an approval (decision 2263b).
 *  `recorded_by`: who recorded it for the member (null: they asked themselves); `told_at`: since when they know (decision 2364). */
export type ErasureRow = Omit<StaffErasure, LaterErasureFields> & Partial<Pick<StaffErasure, LaterErasureFields>>;
export type { ErasureBlocker };
export type ImportPreviewRow = { row: number; action: "create" | "update" | "skip"; reason: string; data: Record<string, unknown>; number_owner?: string;
  /** The term accepting will open (absent without a plan and a date). `ends_on` null: it never ends. */
  term?: { starts_on: string; ends_on: string | null; ended: boolean } };
type ImportPreviewShape = Refine<MemberImportPreview, { mapping: Record<string, string>; suggested_mapping: Record<string, string>;
  counts: { create: number; update: number; skip: number }; rows: ImportPreviewRow[]; source?: "google_sheet";
  /** People whose stored values this file would empty, with the field names. */
  clears: { row: number; email: string; fields: string[] }[] }>;
export type ImportPreview = Omit<ImportPreviewShape, "clears"> & Partial<Pick<ImportPreviewShape, "clears">>;
export type ImportResultRow = { row: number; action: string; reason: string; status: string; email: string };
export type ImportResult = { batch_id: number; counts: Record<string, number>; rows: ImportResultRow[] };
export type FinancialYear = { financial_year_start_month: number; current_label: string; current_start: string; current_end: string;
  presets: { key: string; label: string; start: string; end: string }[] };
export type ReportPayload = { rows: (string | number | null)[][]; meta?: Record<string, unknown> };
export type SummaryStatus = { enabled: boolean; next_run_at: string | null; opted_out: boolean };

const space = (id: number) => `/admin/makerspaces/${id}`;
const json = (method: string, body: unknown) => ({ method, body: JSON.stringify(body) });

export const lifecycleKeys = {
  worklist: (id: number) => ["membership-l4", id, "worklist"] as const,
  register: (id: number, standing: string) => ["membership-l4", id, "register", standing] as const,
  /** Parity O-B2: the register under the shared member-filter contract (query string as the key). */
  registerFiltered: (id: number, query: string) => ["membership-l4", id, "register", "filtered", query] as const,
  titles: (id: number) => ["membership-l4", id, "titles"] as const,
  invites: (id: number) => ["membership-l4", id, "invites"] as const,
  erasure: (id: number) => ["membership-l4", id, "erasure"] as const,
  imported: (id: number) => ["membership-l4", id, "imported"] as const,
  summary: (id: number) => ["membership-l4", id, "summary"] as const,
  financialYear: (id: number) => ["membership-l4", id, "financial-year"] as const,
  member: (membershipId: number, part: string) => ["membership-l4", "member", membershipId, part] as const,
};

export const lifecycleApi = {
  worklist: (id: number) => staffRequest<WorklistRow[]>(`${space(id)}/renewal-worklist`),
  remind: (id: number, membershipIds: number[]) =>
    staffRequest<{ sent: number[]; skipped: number[] }>(`${space(id)}/renewal-reminders`, json("POST", { membership_ids: membershipIds })),
  extend: (membershipId: number, input: { reason: string; days?: number; until?: string }) =>
    staffRequest(`/admin/memberships/${membershipId}/extend`, json("POST", input)),
  register: (id: number, standing: string) =>
    staffRequest<RegisterRow[]>(`${space(id)}/member-register${standing ? `?standing=${encodeURIComponent(standing)}` : ""}`),
  /** Parity O-B2: `query` is the shared member-filter contract (q, chip, plan, title, unit, role, ...). */
  registerFiltered: (id: number, query: string) => staffRequest<RegisterRow[]>(`${space(id)}/member-register${query ? `?${query}` : ""}`),
  registerBulk: (id: number, input: RegisterBulkInput) =>
    staffRequest<RowResult[]>(`${space(id)}/member-register/bulk`, json("POST", input)),
  requestChanges: (id: number, requestId: number, reason: string) =>
    staffRequest<{ id: number; state: string }>(`${space(id)}/join-requests/${requestId}/request-changes`, json("POST", { reason })),
  titles: (id: number) => staffRequest<MemberTitle[]>(`${space(id)}/membership-titles`),
  createTitle: (id: number, input: Partial<MemberTitle>) => staffRequest<MemberTitle>(`${space(id)}/membership-titles`, json("POST", input)),
  archiveTitle: (titleId: number) => staffRequest<MemberTitle>(`/admin/membership-titles/${titleId}`, { method: "DELETE" }),
  invites: (id: number) => staffRequest<InviteLink[]>(`${space(id)}/membership-invite-links`),
  createInvite: (id: number, input: { label: string; plan_id: number | null; max_uses: number; expires_at: string | null; unit_id?: number | null; grouping_values?: Record<string, number> }) =>
    staffRequest<InviteLink>(`${space(id)}/membership-invite-links`, json("POST", input)),
  revokeInvite: (linkId: number) => staffRequest<InviteLink>(`/admin/membership-invite-links/${linkId}/revoke`, { method: "POST" }),
  bulkDecide: (id: number, requestIds: number[], decision: "approve" | "reject", reason = "") =>
    staffRequest<BulkDecideResult[]>(`${space(id)}/join-requests/bulk-decide`,
      json("POST", { request_ids: requestIds, decision, reason })),
  erasure: (id: number, page = 1) => staffRequest<{ count: number; results: ErasureRow[] }>(
    `${space(id)}/erasure-requests${page > 1 ? `?page=${page}` : ""}`),
  decideErasure: (requestId: number, decision: "approve" | "reject", note: string) =>
    staffRequest<ErasureRow>(`/admin/erasure-requests/${requestId}/${decision}`, json("POST", { note })),
  importStep: (id: number, step: "preview" | "apply", body: FormData) =>
    staffRequest<ImportPreview | ImportResult>(`${space(id)}/members/import/${step}`, { method: "POST", body }),
  summary: (id: number) => staffRequest<SummaryStatus>(`${space(id)}/membership-summary`),
  setSummary: (id: number, input: { enabled?: boolean; opted_out?: boolean }) =>
    staffRequest<SummaryStatus>(`${space(id)}/membership-summary`, json("PUT", input)),
  financialYear: (id: number) => staffRequest<FinancialYear>(`${space(id)}/financial-year`),
  report: (id: number, key: string, params: Record<string, string>) =>
    staffRequest<ReportPayload>(`/admin/makerspace/${id}/analytics/${key}?${new URLSearchParams(params)}`),
  setFinancialYear: (id: number, month: number) =>
    staffRequest<FinancialYear>(`${space(id)}/financial-year`, json("PUT", { financial_year_start_month: month })),
  record: (membershipId: number) => staffRequest<MemberRecord>(`/admin/memberships/${membershipId}/record`),
  saveRecord: (membershipId: number, input: Partial<MemberRecord>) =>
    staffRequest<MemberRecord>(`/admin/memberships/${membershipId}/record`, json("PUT", input)),
  memberTitles: (membershipId: number) => staffRequest<TitleAssignment[]>(`/admin/memberships/${membershipId}/titles`),
  assignTitle: (membershipId: number, titleId: number, primary: boolean) =>
    staffRequest<TitleAssignment[]>(`/admin/memberships/${membershipId}/titles`, json("POST", { title_id: titleId, primary })),
  unassignTitle: (membershipId: number, titleId: number) =>
    staffRequest<TitleAssignment[]>(`/admin/memberships/${membershipId}/titles/${titleId}`, { method: "DELETE" }),
  history: (membershipId: number) => staffRequest<TimelineEntry[]>(`/admin/memberships/${membershipId}/history`),
  consents: (membershipId: number) => staffRequest<ConsentRow[]>(`/admin/memberships/${membershipId}/consents`),
};

export const STANDING_LABELS: Record<Standing, string> = {
  upcoming: t`Upcoming`, active: t`Active`, ending_soon: t`Ending soon`, grace: t`In grace`, ended: t`Ended`,
  lapsed: t`Lapsed`, cancelled: t`Cancelled`, no_term: t`No term`,
};

export function standingTone(standing: Standing): "success" | "warn" | "danger" | "neutral" | "info" {
  if (standing === "active") return "success";
  if (standing === "ending_soon" || standing === "grace") return "warn";
  if (standing === "lapsed" || standing === "cancelled") return "danger";
  if (standing === "upcoming") return "info";
  return "neutral";
}

/** A CSV the browser can save: quotes every cell, doubles embedded quotes. */
export function toCsv(rows: Record<string, unknown>[], columns: string[]) {
  const cell = (value: unknown) => `"${String(value ?? "").replace(/"/g, '""')}"`;
  return [columns.map(cell).join(","), ...rows.map((row) => columns.map((column) => cell(row[column])).join(","))].join("\n");
}

/** A report's matrix (header row first) as one object per row. */
export function reportRecords(payload?: ReportPayload) {
  const [header, ...rows] = payload?.rows ?? [];
  return rows.map((row) => Object.fromEntries((header ?? []).map((key, index) => [String(key), row[index]])));
}

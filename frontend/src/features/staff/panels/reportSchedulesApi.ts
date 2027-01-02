import { t } from "@lingui/core/macro";
import type { ReportDelivery as ApiReportDelivery, ReportSchedule as ApiReportSchedule } from "../../../generated/api";
import { StructuredApiError, staffRequest } from "../../../lib/api";
import type { NotificationDestination } from "../notificationDestinationTypes";

export type ReportDelivery = ApiReportDelivery;

/** The API marks a field with a default as optional, for the requests; an answer always carries it. */
export type ReportSchedule = Pick<ApiReportSchedule, "id" | "makerspace" | "last_run_at" | "last_delivery" | "created_by" | "created_at" | "updated_at">
  & Partial<Pick<ApiReportSchedule, "blocked_reason" | "can_take_over" | "take_over_drops" | "holds_names">> & {
  report_key: string;
  filters: { window_days?: number; period?: "previous_month"; start?: string; end?: string; status?: string; subject_type?: string; months?: number };
  grain: string;
  format: "csv" | "xlsx";
  cadence: "daily" | "weekly" | "monthly";
  next_run_at: string;
  is_active: boolean;
  destination: number | null;
  recipient_emails: string[];
  condition?: { non_empty?: boolean; metric?: string; operator?: string; value?: string; currency?: string };
  recipient_roles?: string[];
  recipient_actions?: string[];
};

export type ReportScheduleInput = {
  report_key: string;
  grain: string;
  format: ReportSchedule["format"];
  cadence: ReportSchedule["cadence"];
  destination: number | null;
  recipient_emails: string[];
  filters: ReportSchedule["filters"];
  condition?: ReportSchedule["condition"];
  recipient_roles?: string[];
  recipient_actions?: string[];
};

export const cadences = (): [ReportSchedule["cadence"], string][] => [
  ["daily", t`Daily`],
  ["weekly", t`Weekly`],
  ["monthly", t`Monthly`],
];

export const comparisonOptions = [["gt", ">"], ["gte", "≥"], ["lt", "<"], ["lte", "≤"], ["eq", "="]];

export function deliveryStatusLabel(status: string) {
  switch (status) {
    case "sent": return t`Sent`;
    case "failed": return t`Failed`;
    case "waiting": return t`Waiting to be sent`;
    default: return t`Unknown status`;
  }
}

export const MAX_RECIPIENT_EMAILS = 10;

export const reportScheduleKeys = {
  list: (makerspaceId: number) => ["report-schedules", makerspaceId] as const,
  destinations: (makerspaceId: number) => ["notification-destinations", makerspaceId] as const,
};

/** The list is a page (`usePaginatedQuery`), like every list endpoint. */
export const schedulesPath = (makerspaceId: number) => `/admin/makerspaces/${makerspaceId}/report-schedules`;

export function createSchedule(makerspaceId: number, input: ReportScheduleInput) {
  return staffRequest<ReportSchedule>(schedulesPath(makerspaceId), {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function updateSchedule(id: number, input: Partial<ReportScheduleInput> & { is_active?: boolean }) {
  return staffRequest<ReportSchedule>(`/admin/report-schedules/${id}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export function deleteSchedule(id: number) {
  return staffRequest<void>(`/admin/report-schedules/${id}`, { method: "DELETE" });
}

export function runScheduleNow(id: number) {
  return staffRequest<ReportDelivery>(`/admin/report-schedules/${id}/run-now`, { method: "POST" });
}

export type TakeOverConfirmation = {
  recipient_emails: string[];
  recipient_roles: string[];
  recipient_actions: string[];
  destination: number | null;
};

/** A space manager becomes the owner of a paused schedule. */
export function takeOverSchedule(id: number, confirmation: TakeOverConfirmation) {
  return staffRequest<ReportSchedule>(`/admin/report-schedules/${id}/take-over`, {
    method: "POST", body: JSON.stringify(confirmation) });
}

/** Chat rooms only: the serializer rejects any destination outside the chat channels. */
export function listChatDestinations(makerspaceId: number) {
  return staffRequest<NotificationDestination[]>(`/admin/makerspace/${makerspaceId}/notification-destinations`);
}

/** Split a pasted list on commas, whitespace or newlines; blanks and duplicates drop out. */
export function parseRecipientEmails(raw: string) {
  return [...new Set(raw.split(/[\s,;]+/).map((item) => item.trim()).filter(Boolean))];
}

export function scheduleErrorText(error: unknown, fallback: string) {
  if (error instanceof StructuredApiError) {
    if (error.code === "report_schedule_skipped") return t`The schedule is inactive or was skipped, so nothing was generated.`;
    return error.message || fallback;
  }
  return error instanceof Error ? error.message : fallback;
}

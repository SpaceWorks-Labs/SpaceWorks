import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../../lib/api";
import { keyed, sendOnce } from "../eventProgramme/useOperationId";
import { imageUploadMime } from "../../../components/ui/galleryUpload";
import { uploadToStorage, type PrintUpload } from "../../printing/publicApi";
import { invalidateInventoryViews } from "../queryInvalidation";

export type IssueArea = "machines" | "inventory" | "rooms";
export type IssueState = "reported" | "triaged" | "assigned" | "in_progress" | "fixed" | "closed" | "rejected";
export type SubjectType = "machine" | "inventory_product" | "inventory_asset" | "bookable_space";
export type Assignee = { id: number; contact_id: number | null; person_id: number | null; name: string };
export type Issue = {
  id: number; area: IssueArea; subject_type: SubjectType; subject_id: number; subject_label: string;
  source: "loan" | "booking" | "machine_job" | "staff"; title: string; state: IssueState;
  priority: "low" | "normal" | "high" | "urgent"; quote_state: "none" | "pending" | "approved" | "declined";
  reporter_name: string; assignees: Assignee[]; work_order_id: number | null; created_at: string; updated_at: string;
  fixed_at: string | null; closed_at: string | null;
};
export type IssueEvent = { id: number; kind: string; actor_name: string; contact_name: string; note: string;
  occurred_on: string | null; amount: string | null; currency: string; created_at: string };
export type IssueDetail = Issue & {
  description: string; resolution: string; reporter_email: string; quote_amount: string | null; quote_currency: string; space_currency?: string;
  /** Who hears that the repair is over; "" when nobody does. */
  told_on_close?: "reporter" | "borrower" | "";
  quote_note: string; quote_contact_id: number | null; payout_entry_id: number | null; reporter_notified_at: string | null;
  events: IssueEvent[]; photos: { id: number; stage: string; url: string; created_at: string }[];
  dispatches: { id: number; contact_id: number; contact_name: string; channel: string; status: "queued" | "sending" | "delivered" | "failed";
    failure_code: string; sent_at: string }[];
  parts: { id: number; kind: "used" | "needed"; name: string; quantity: number; to_buy_item_id: number | null }[];
  viewer_role: "manager" | "technician"; default_contact_ids: number[];
};
type Page<T> = { count: number; next: string | null; previous: string | null; results: T[] };

export const STATE_LABELS: Record<IssueState, string> = {
  reported: t`Reported`, triaged: t`Triaged`, assigned: t`Assigned`, in_progress: t`In progress`, fixed: t`Fixed`,
  closed: t`Closed`, rejected: t`Rejected`,
};
export const AREA_LABELS: Record<IssueArea, string> = { machines: t`Machine`, inventory: t`Item`, rooms: t`Room` };
export const OPEN_STATES: IssueState[] = ["reported", "triaged", "assigned", "in_progress"];
export function stateTone(state: IssueState) {
  return state === "reported" ? "warn" as const : state === "in_progress" ? "accent" as const
    : state === "fixed" || state === "closed" ? "success" as const : state === "rejected" ? "danger" as const : "neutral" as const;
}

export const repairKeys = {
  all: ["repairs"] as const,
  list: (msId: number, query: string) => ["repairs", "issues", msId, query] as const,
  mine: (msId: number, page: number) => ["repairs", "mine", msId, page] as const,
  detail: (id: number) => ["repairs", "issue", id] as const,
};

export function useIssues(msId: number, query: string, enabled = true) {
  return useQuery({ queryKey: repairKeys.list(msId, query), enabled,
    queryFn: () => staffRequest<Page<Issue>>(`/admin/makerspaces/${msId}/issues?${query}`) });
}

export function useMyJobs(msId: number, page = 1, enabled = true) {
  return useQuery({ queryKey: repairKeys.mine(msId, page), enabled,
    queryFn: () => staffRequest<Page<Issue>>(`/admin/makerspaces/${msId}/my-jobs?page=${page}`) });
}

export function useIssue(id: number | null) {
  return useQuery({ queryKey: repairKeys.detail(id ?? 0), enabled: !!id,
    queryFn: () => staffRequest<IssueDetail>(`/admin/issues/${id}`) });
}

export type IssueStep = "triage" | "reject" | "assign" | "unassign" | "dispatch" | "start" | "work-log" | "parts"
  | "quote" | "approve" | "payout" | "fix" | "close";

/** Every lifecycle step answers the refreshed issue; queues and stock views refresh too. */
export function useIssueStep(id: number, makerspaceId?: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ step, body = {} }: { step: IssueStep; body?: Record<string, unknown> }) =>
      step === "parts"
        // money-once: a used part leaves the stock, a needed one goes on the To-Buy list; a lost answer keeps its key.
        ? sendOnce(`repair-part:${id}`, body, key => staffRequest<IssueDetail>(`/admin/issues/${id}/parts`, { method: "POST", body: JSON.stringify(body), ...keyed(key) }))
        : staffRequest<IssueDetail>(`/admin/issues/${id}/${step}`, { method: "POST", body: JSON.stringify(body) }),
    onError: (_error, { step }) => { if (step === "parts") void client.invalidateQueries({ queryKey: repairKeys.all }); },
    onSuccess: (issue, { step, body }) => {
      client.setQueryData(repairKeys.detail(id), issue);
      void client.invalidateQueries({ queryKey: repairKeys.all });
      void client.invalidateQueries({ queryKey: ["work-orders"] });
      void client.invalidateQueries({ queryKey: ["procurement"] });
      if (step === "parts" && body?.kind === "used") void invalidateInventoryViews(client, makerspaceId);
    },
  });
}

export function useOpenIssue(msId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { subject_type: SubjectType; subject_id: number; title: string; description?: string; priority?: string }) =>
      staffRequest<IssueDetail>(`/admin/makerspaces/${msId}/issues`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: repairKeys.all }); },
  });
}

/** Presign a private photo (staging key), send the bytes, and return the token the step attaches. */
export async function uploadIssuePhoto(msId: number, file: File) {
  const staged = await staffRequest<{ photo_token: string; upload: PrintUpload; max_bytes: number }>(
    `/admin/makerspaces/${msId}/issues/photos`, { method: "POST", body: JSON.stringify({ content_type: imageUploadMime(file), size: file.size }) });
  if (file.size > staged.max_bytes) throw new Error(t`${ph({ fileName: file.name })} is larger than ${ph({ maxMegabytes: Math.floor(staged.max_bytes / 1_048_576) })} MB.`);
  await uploadToStorage({ ...staged.upload, fields: staged.upload.fields ?? {} }, file);
  return staged.photo_token;
}

export type ServiceStateBody = { subject_type: SubjectType; subject_id: number; in_service: boolean; reason?: string;
  expected_back_at?: string | null; quantity?: number | null; mode?: "block" | "warn"; issue_id?: number | null };
export type ServiceStateResult = { state: string; outage_id: number | null;
  affected_bookings: { id: number; starts_at: string; ends_at: string; status: string }[] };

/** Read-only preview of what a room outage would meet; event titles only where the viewer may see them. */
export type RoomOutageImpact = {
  already_out_of_service: boolean; booking_count: number;
  bookings: { id: number; starts_at: string; ends_at: string; status: string }[];
  events: { event_id: number; title: string; event_status: string }[]; other_event_bookings: number;
};

export function useRoomOutageImpact(msId: number, roomId: number | null, expectedBackAt: string | null) {
  const params = new URLSearchParams({ room_id: String(roomId ?? 0) });
  if (expectedBackAt) params.set("expected_back_at", expectedBackAt);
  return useQuery({
    queryKey: ["room-outages", "impact", msId, roomId, expectedBackAt], enabled: roomId !== null, retry: false,
    queryFn: ({ signal }) => staffRequest<RoomOutageImpact>(`/admin/makerspaces/${msId}/room-outages/impact?${params}`, { signal }),
  });
}

export function useServiceState(msId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: ServiceStateBody) => staffRequest<ServiceStateResult>(`/admin/makerspaces/${msId}/service-state`,
      { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (_result, { subject_type }) => Promise.all([client.invalidateQueries({ queryKey: repairKeys.all }),
      client.invalidateQueries({ queryKey: ["machines"] }), client.invalidateQueries({ queryKey: ["room-outages"] }),
      ...(subject_type === "inventory_product" || subject_type === "inventory_asset" ? [invalidateInventoryViews(client, msId)] : [])]),
  });
}

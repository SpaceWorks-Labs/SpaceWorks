import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type {
  IssueEvent, IssueReportDetail, IssueReportList, IssuePhotoUploadResponse, IssueQueuePage, MaintenanceIssueAreaEnum, MaintenanceIssueReportStateEnum,
  MaintenanceIssueSubjectTypeEnum, MyRepairJobPage, OutageImpact, ServiceStateResult, TechnicianDispatch,
} from "../../../generated/api";
import { staffRequest } from "../../../lib/api";
import type { Refine } from "../../../lib/wireTypes";
import { keyed, sendOnce } from "../eventProgramme/useOperationId";
import { imageUploadMime } from "../../../components/ui/galleryUpload";
import { uploadToStorage, type PrintUpload } from "../../printing/publicApi";
import { invalidateInventoryViews } from "../queryInvalidation";

export type IssueArea = MaintenanceIssueAreaEnum;
export type IssueState = MaintenanceIssueReportStateEnum;
export type SubjectType = MaintenanceIssueSubjectTypeEnum;
/** The API description marks a field with a default as optional, for the requests; an answer always carries it. */
type Kept = "state" | "priority" | "quote_state" | "fixed_at" | "closed_at";
type KeptDetail = Kept | "resolution" | "quote_amount" | "quote_currency" | "quote_note" | "reporter_notified_at";
export type Issue = Omit<IssueReportList, Kept> & Required<Pick<IssueReportList, Kept>>;
/** `told_on_close`: who hears that the repair is over; "" when nobody does. */
export type IssueDetail = Refine<Omit<IssueReportDetail, KeptDetail> & Required<Pick<IssueReportDetail, KeptDetail>>, {
  told_on_close: "reporter" | "borrower" | ""; viewer_role: "manager" | "technician";
  events: Required<IssueEvent>[]; dispatches: Required<TechnicianDispatch>[];
}>;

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
    queryFn: () => staffRequest<Refine<IssueQueuePage, { results: Issue[] }>>(`/admin/makerspaces/${msId}/issues?${query}`) });
}

export function useMyJobs(msId: number, page = 1, enabled = true) {
  return useQuery({ queryKey: repairKeys.mine(msId, page), enabled,
    queryFn: () => staffRequest<Refine<MyRepairJobPage, { results: Issue[] }>>(`/admin/makerspaces/${msId}/my-jobs?page=${page}`) });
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
  const staged = await staffRequest<Refine<IssuePhotoUploadResponse, { upload: PrintUpload }>>(
    `/admin/makerspaces/${msId}/issues/photos`, { method: "POST", body: JSON.stringify({ content_type: imageUploadMime(file), size: file.size }) });
  if (file.size > staged.max_bytes) throw new Error(t`${ph({ fileName: file.name })} is larger than ${ph({ maxMegabytes: Math.floor(staged.max_bytes / 1_048_576) })} MB.`);
  await uploadToStorage({ ...staged.upload, fields: staged.upload.fields ?? {} }, file);
  return staged.photo_token;
}

export type ServiceStateBody = { subject_type: SubjectType; subject_id: number; in_service: boolean; reason?: string;
  expected_back_at?: string | null; quantity?: number | null; mode?: "block" | "warn"; issue_id?: number | null };
export type { ServiceStateResult };

/** Read-only preview of what a room outage would meet; event titles only where the viewer may see them. */
export function useRoomOutageImpact(msId: number, roomId: number | null, expectedBackAt: string | null) {
  const params = new URLSearchParams({ room_id: String(roomId ?? 0) });
  if (expectedBackAt) params.set("expected_back_at", expectedBackAt);
  return useQuery({
    queryKey: ["room-outages", "impact", msId, roomId, expectedBackAt], enabled: roomId !== null, retry: false,
    queryFn: ({ signal }) => staffRequest<OutageImpact>(`/admin/makerspaces/${msId}/room-outages/impact?${params}`, { signal }),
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

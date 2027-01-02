import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import type { MachineServiceRequest } from "../../../../generated/api";
import { staffRequest } from "../../../../lib/api";
import { saveBody, type SaveBody } from "../../../../lib/groupedChanges";
import { machineKeys } from "../../machinesApi";
import { poolQueryKey } from "./servicePools";

/** The staff job row plus the uniform job-flow columns (#140-#142) the generated schema does not carry yet. */
export type StaffJob = Omit<MachineServiceRequest, "status"> & {
  status: MachineServiceRequest["status"] | "changes_requested" | "quoted" | "uncollected";
  queued_at?: string | null; urgent?: boolean; urgent_reason?: string; needed_by?: string | null; copies?: number;
  own_material?: boolean; material_note?: string; member_estimate_minutes?: number | null;
  preassigned_machine_id?: number | null; batch_id?: number | null; changes_requested_at?: string | null;
  event?: { id: number; title: string } | null;
  changes_code?: string; changes_message?: string; member_note?: string; reject_code?: string;
  quote_snapshot?: { total?: string; currency?: string } | null; quoted_at?: string | null;
  quote_expires_at?: string | null; quote_approved_at?: string | null; prepay?: boolean; fail_code?: string;
  fail_fault?: string; reprint_covered?: boolean; payment_refunded?: boolean; failure_outcome?: string; auto_requeue_count?: number; pickup_location?: string;
  pickup_reminders_sent?: number; uncollected_at?: string | null; collected_by_name?: string; reprint_of_id?: number | null;
  /** #142 OQ-6: why the job may miss its needed-by date (a flag only; empty when on track). */
  at_risk_reasons?: string[];
  accepted_extensions?: string[];
};

export type BoardLane = { machine_id: number; machine_name: string; status: string; locked_out: boolean; running: StaffJob[]; assigned: StaffJob[] };
export type JobBoard = {
  machine_type_id: number; lanes: BoardLane[]; queue: StaffJob[]; review: StaffJob[]; waiting_on_member: StaffJob[];
  ready: StaffJob[]; overdue_pickup_ids: number[]; no_show_member_ids: number[];
  /** persona-fx-machines F7: failed jobs that staff must decide on (no automatic re-run or charge). */
  needs_decision?: StaffJob[];
};

export type JobSettings = {
  accepts_job_requests: boolean; quote_mode: "auto" | "off" | "above" | "always"; quote_above_amount: string | null;
  payment_timing: "completion" | "prepay"; member_fault_charge: "none" | "material_only" | "full";
  max_open_jobs: number | null; max_job_minutes: number | null; runs_unattended: boolean | null; file_groups: string[];
};

export type BoardAction = "accept" | "reject" | "start" | "complete" | "fail" | "collect" | "quote" | "request-changes"
  | "queue-now" | "run-free" | "reorder" | "urgent" | "assign" | "uncollected" | "reprint" | "close-failed";

export const jobBoardKey = (makerspaceId: number, typeId: number) => ["machine-job-board", makerspaceId, typeId] as const;
export const jobSettingsKey = (makerspaceId: number, typeId: number) => ["machine-job-settings", makerspaceId, typeId] as const;

/** `code` of a structured API error, read by shape so a mocked api module cannot break it. */
export function errorCode(error: unknown): string | undefined {
  const code = (error as { code?: unknown } | null)?.code;
  return typeof code === "string" ? code : undefined;
}

/** Invalidate the shared projections of a job write, including board tabs that are currently hidden. */
export function invalidateJobViews(client: QueryClient, makerspaceId: number, typeId?: number,
  jobs: readonly { id: number; machineId?: number | null }[] = [], machineId?: number) {
  const typeSuffix = typeId === undefined ? [makerspaceId] : [makerspaceId, typeId];
  const keys = [
    typeId === undefined ? ["machine-job-board", makerspaceId] : jobBoardKey(makerspaceId, typeId),
    ["machine-service-requests", makerspaceId], ["machine-service-handover", makerspaceId],
    ["machine-service-manual", ...typeSuffix], ["printer-service-report", ...typeSuffix],
    ["machine-related-jobs", makerspaceId], ["dashboard-print-queue", makerspaceId], ["dashboard", makerspaceId],
    ["operations-report"], poolQueryKey(makerspaceId), machineKeys.list(makerspaceId),
    ...jobs.map(job => ["machine-service-job", job.id]),
  ];
  const machines = new Set([machineId, ...jobs.map(job => job.machineId)].filter(id => id != null));
  return Promise.all([
    ...keys.map(queryKey => client.invalidateQueries({ queryKey })),
    ...Array.from(machines).flatMap(id => [
      client.invalidateQueries({ queryKey: machineKeys.detail(id) }),
      client.invalidateQueries({ queryKey: machineKeys.usage(id) }),
      client.invalidateQueries({ queryKey: machineKeys.consumables(id) }),
    ]),
  ]);
}

export function useJobInvalidation(makerspaceId: number, typeId: number) {
  const client = useQueryClient();
  return (jobs: readonly Pick<StaffJob, "id" | "assigned_machine">[] = [], machineId?: number) =>
    invalidateJobViews(client, makerspaceId, typeId,
      jobs.map(job => ({ id: job.id, machineId: job.assigned_machine?.id })), machineId);
}

export function useJobBoard(makerspaceId: number, typeId: number, enabled: boolean) {
  return useQuery({
    queryKey: jobBoardKey(makerspaceId, typeId), enabled,
    queryFn: () => staffRequest<JobBoard>(`/admin/makerspaces/${makerspaceId}/machine-service/board?machine_type_id=${typeId}`),
  });
}

export function useJobAction(makerspaceId: number, typeId: number) {
  const invalidate = useJobInvalidation(makerspaceId, typeId);
  return useMutation({
    networkMode: "always", // a printer agent runs what is started here: never later, by itself (screens-02b-r6 F1)
    mutationFn: ({ id, action, body = {} }: { id: number; action: BoardAction; body?: object; machineId?: number }) =>
      staffRequest<StaffJob>(`/admin/machine-service/requests/${id}/${action}`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (job, { id, machineId }) => { void invalidate([{ id, assigned_machine: job.assigned_machine }], machineId); },
  });
}

export type BatchStartBody = { job_ids: number[]; machine_id: number; plans?: Record<string, object>; note?: string };
export type BatchCompleteBody = { actual_minutes: number; actual_quantity?: string; splits?: { minutes?: Record<string, number>; quantity?: Record<string, string> }; pickup_location?: string };

export function useBatchStart(makerspaceId: number, typeId: number) {
  const invalidate = useJobInvalidation(makerspaceId, typeId);
  return useMutation({
    networkMode: "always", // a printer agent runs what is started here: never later, by itself (screens-02b-r6 F1)
    mutationFn: (body: BatchStartBody) => staffRequest<{ batch_id: number; jobs: StaffJob[] }>(
      `/admin/makerspaces/${makerspaceId}/machine-service/batches`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: ({ jobs }, body) => { void invalidate(jobs, body.machine_id); },
  });
}

export function useBatchComplete(makerspaceId: number, typeId: number) {
  const invalidate = useJobInvalidation(makerspaceId, typeId);
  return useMutation({
    mutationFn: ({ batchId, body }: { batchId: number; body: BatchCompleteBody }) => staffRequest<{ batch_id: number; jobs: StaffJob[] }>(
      `/admin/machine-service/batches/${batchId}/complete`, { method: "POST", body: JSON.stringify(body) }),
    onSuccess: ({ jobs }) => { void invalidate(jobs); },
  });
}

const settingsPath = (makerspaceId: number, typeId: number) => `/admin/makerspaces/${makerspaceId}/machine-types/${typeId}/job-settings`;

export function useJobSettings(makerspaceId: number, typeId: number, enabled: boolean) {
  return useQuery({ queryKey: jobSettingsKey(makerspaceId, typeId), enabled, retry: false,
    queryFn: () => staffRequest<JobSettings>(settingsPath(makerspaceId, typeId)) });
}

export function useSaveJobSettings(makerspaceId: number, typeId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: SaveBody<JobSettings>) => staffRequest<JobSettings>(settingsPath(makerspaceId, typeId), { method: "PUT", body: JSON.stringify(await saveBody(body)) }),
    onSuccess: (data) => client.setQueryData(jobSettingsKey(makerspaceId, typeId), data),
  });
}

import { ph, t } from "@lingui/core/macro";
import { keepPreviousData, useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../../../lib/api";
import { keyed, sendOnce } from "../../eventProgramme/useOperationId";
import { StructuredApiError } from "../../../../lib/api/errors";
import { imageUploadMime } from "../../../../components/ui/galleryUpload";
import { loadDocumentInWindow } from "../../machineDocumentsApi";
import { machineKeys } from "../../machinesApi";
import { uploadToStorage } from "../../../../lib/storageUpload";

export type MaintenanceDocument = {
  id: number;
  log_id: number;
  object_key: string;
  original_filename?: string;
  content_type?: string;
  size_bytes: number;
  uploaded_by_id: number | null;
  created_at: string;
};
export type MaintenanceSchedule = {
  id: number;
  machine_id: number;
  description: string;
  interval_days: number;
  trigger?: "days" | "usage" | "both";
  usage_hours?: string | null;
  job_count?: number | null;
  anchor?: "completion" | "calendar";
  next_due: string;
  is_active: boolean;
  created_by_id: number | null;
  created_at: string;
  updated_at: string;
  overdue: boolean;
  /** Lock the machine out (no job starts) while this schedule is overdue. */
  blocks_use?: boolean;
};
export type MaintenanceLog = {
  id: number;
  machine_id: number;
  performed_by_id: number | null;
  performed_at: string;
  summary: string;
  cost: string | null;
  cost_currency?: string;
  parts_note: string;
  created_at: string;
  documents: MaintenanceDocument[];
};
export type MaintenancePage<T> = {
  count: number;
  next?: string | null;
  previous?: string | null;
  results: T[];
};
export type ScheduleInput = {
  description: string;
  interval_days: number;
  trigger?: "days" | "usage" | "both";
  usage_hours?: string | null;
  job_count?: number | null;
  anchor?: "completion" | "calendar";
  next_due: string;
  blocks_use?: boolean;
};
export type LogInput = {
  summary: string;
  performed_at?: string;
  cost?: string | null;
  cost_method?: string;
  parts_note?: string;
  set_idle?: boolean;
  schedule_id?: number;
};
export type UploadContract = {
  object_key: string;
  upload: {
    url: string;
    method?: string;
    fields?: Record<string, string>;
    headers?: Record<string, string>;
  };
};
export type MaintenanceDocumentUpload = { object_key: string; original_filename: string };

export const maintenanceKeys = {
  schedules: (machineId: number) => ["maintenance", "schedules", machineId] as const,
  logs: (machineId: number) => ["maintenance", "logs", machineId] as const,
  logDocuments: (logId: number) => ["maintenance", "documents", logId] as const,
};

const schedulePath = (makerspaceId: number, machineId: number) =>
  `/admin/makerspaces/${makerspaceId}/machines/${machineId}/maintenance/schedules/`;
const logPath = (makerspaceId: number, machineId: number) =>
  `/admin/makerspaces/${makerspaceId}/machines/${machineId}/maintenance/logs/`;

/** Rows the server sends per page (`MaintenancePagination`). */
export const MAINTENANCE_PAGE_SIZE = 100;
const onPage = (path: string, page: number) => page > 1 ? `${path}?page=${page}` : path;

const schedulesPage = (makerspaceId: number, machineId: number, page: number) => ({
  queryKey: [...maintenanceKeys.schedules(machineId), page],
  queryFn: () => staffRequest<MaintenancePage<MaintenanceSchedule>>(
    onPage(schedulePath(makerspaceId, machineId), page),
  ),
});

export function useMaintenanceSchedules(
  makerspaceId: number, machineId: number, enabled: boolean, page = 1,
) {
  return useQuery({ ...schedulesPage(makerspaceId, machineId, page), placeholderData: keepPreviousData, enabled });
}

/** Every schedule of a machine, for a count that must be right. `data` is there only once all pages are (screens-02b L2). */
export function useAllMaintenanceSchedules(makerspaceId: number, machineId: number, enabled: boolean) {
  const first = useQuery({ ...schedulesPage(makerspaceId, machineId, 1), enabled });
  const more = Math.max(0, Math.ceil((first.data?.count ?? 0) / MAINTENANCE_PAGE_SIZE) - 1);
  const rest = useQueries({ queries: Array.from({ length: more }, (_, index) => ({ ...schedulesPage(makerspaceId, machineId, index + 2), enabled })) });
  const pages = [first, ...rest];
  const isSuccess = pages.every(page => page.isSuccess);
  return {
    data: isSuccess ? pages.flatMap(page => page.data?.results ?? []) : undefined,
    isSuccess,
    isError: pages.some(page => page.isError),
    refetch: () => Promise.all(pages.filter(page => page.isError).map(page => page.refetch())),
  };
}

export function useMaintenanceLogs(
  makerspaceId: number, machineId: number, enabled: boolean, page = 1,
) {
  return useQuery({
    queryKey: [...maintenanceKeys.logs(machineId), page],
    queryFn: () => staffRequest<MaintenancePage<MaintenanceLog>>(
      onPage(logPath(makerspaceId, machineId), page),
    ),
    placeholderData: keepPreviousData,
    enabled,
  });
}

function useScheduleInvalidation(makerspaceId: number, machineId: number) {
  const client = useQueryClient();
  return async () => {
    await Promise.all([
      client.invalidateQueries({ queryKey: maintenanceKeys.schedules(machineId) }),
      client.invalidateQueries({ queryKey: ["dashboard", makerspaceId] }),
      client.invalidateQueries({ queryKey: ["machine-lockout", machineId] }),
    ]);
  };
}

export function useCreateMaintenanceSchedule(makerspaceId: number, machineId: number) {
  const invalidate = useScheduleInvalidation(makerspaceId, machineId);
  return useMutation({
    mutationFn: (input: ScheduleInput) =>
      staffRequest<MaintenanceSchedule>(schedulePath(makerspaceId, machineId), {
        method: "POST", body: JSON.stringify(input),
      }),
    onSuccess: invalidate,
  });
}

export function useUpdateMaintenanceSchedule(makerspaceId: number, machineId: number) {
  const invalidate = useScheduleInvalidation(makerspaceId, machineId);
  return useMutation({
    mutationFn: ({ id, input }: { id: number; input: Partial<ScheduleInput> }) =>
      staffRequest<MaintenanceSchedule>(`/admin/maintenance/schedules/${id}/`, {
        method: "PATCH", body: JSON.stringify(input),
      }),
    onSuccess: invalidate,
  });
}

export function useDeactivateMaintenanceSchedule(makerspaceId: number, machineId: number) {
  const invalidate = useScheduleInvalidation(makerspaceId, machineId);
  return useMutation({
    mutationFn: (id: number) =>
      staffRequest<MaintenanceSchedule>(
        `/admin/maintenance/schedules/${id}/deactivate/`,
        { method: "POST", body: JSON.stringify({}) },
      ),
    onSuccess: invalidate,
  });
}

export function useLogMaintenance(makerspaceId: number, machineId: number) {
  const client = useQueryClient();
  const refresh = () => Promise.all([
    client.invalidateQueries({ queryKey: maintenanceKeys.logs(machineId) }),
    client.invalidateQueries({ queryKey: maintenanceKeys.schedules(machineId) }),
    client.invalidateQueries({ queryKey: machineKeys.detail(machineId) }),
    client.invalidateQueries({ queryKey: machineKeys.all }),
    client.invalidateQueries({ queryKey: ["dashboard", makerspaceId] }),
    client.invalidateQueries({ queryKey: ["machine-lockout", machineId] }),
    client.invalidateQueries({ queryKey: ["machine-downtime", machineId] }),
  ]);
  return useMutation({
    // money-once: a log with a cost is money, so the same log after a lost answer keeps its key and is booked once.
    mutationFn: (input: LogInput) => sendOnce(`maintenance-log:${machineId}`, input, key =>
      staffRequest<MaintenanceLog>(logPath(makerspaceId, machineId), {
        method: "POST", body: JSON.stringify(input), ...keyed(key),
      })),
    onSuccess: async () => { await refresh(); },
    // A lost answer may have been saved, so the lists are loaded again; a refusal changed nothing.
    onError: async error => { if (!(error instanceof StructuredApiError)) await refresh(); },
  });
}

export function usePresignMaintenanceDocument(logId: number) {
  return useMutation({
    mutationFn: (file: File) => staffRequest<UploadContract>(
      `/admin/maintenance/logs/${logId}/documents/presign/`,
      {
        method: "POST",
        body: JSON.stringify({
          filename: file.name,
          size: file.size,
          content_type: imageUploadMime(file) || "application/octet-stream",
        }),
      },
    ),
  });
}

export function useFinalizeMaintenanceDocument(machineId: number, logId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (upload: MaintenanceDocumentUpload) => staffRequest<MaintenanceDocument>(
      `/admin/maintenance/logs/${logId}/documents/`,
      { method: "POST", body: JSON.stringify(upload) },
    ),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: maintenanceKeys.logs(machineId) }),
        client.invalidateQueries({ queryKey: maintenanceKeys.logDocuments(logId) }),
      ]);
    },
  });
}

export function useMaintenanceDocumentUrl() {
  return useMutation({
    mutationFn: ({ id, tab }: { id: number; tab: Window | null }) => loadDocumentInWindow(
      tab, () => staffRequest<{ url: string }>(`/admin/maintenance/log-documents/${id}/url/`),
    ),
  });
}

export function useDeleteMaintenanceDocument(machineId: number, logId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => staffRequest<void>(
      `/admin/maintenance/log-documents/${id}/`, { method: "DELETE" },
    ),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: maintenanceKeys.logs(machineId) }),
        client.invalidateQueries({ queryKey: maintenanceKeys.logDocuments(logId) }),
      ]);
    },
  });
}

export async function uploadToContract(file: File, contract: UploadContract) {
  if (contract.upload.method === "PUT") {
    const response = await uploadToStorage(contract.upload.url, {
      method: "PUT", body: file, headers: contract.upload.headers,
    });
    if (!response.ok) throw new Error(t`Storage upload failed (${ph({ status: response.status })})`);
    return;
  }
  const body = new FormData();
  Object.entries(contract.upload.fields ?? {}).forEach(([key, value]) => body.append(key, value));
  body.append("file", file);
  const response = await uploadToStorage(contract.upload.url, { method: "POST", body });
  if (!response.ok) throw new Error(t`Storage upload failed (${ph({ status: response.status })})`);
}

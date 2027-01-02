import type {
  MachineAccessCandidate, MachineAccessCandidates, MachineAccessGrant as ApiMachineAccessGrant, MachineAccessGrantFailure, MemberAccessGrant,
  MemberMachineAccess, OpenAccess,
} from "../../generated/api";
import { memberRequest, staffRequest } from "../../lib/api";

/** Decision 319: machine use is granted by the space manager, per machine or per machine type. */
export type AccessStatus = "live" | "expired" | "revoked";
export type MachineAccessGrant = Pick<ApiMachineAccessGrant, "id" | "member" | "member_name" | "granted_by_name">
  & Required<Pick<ApiMachineAccessGrant, "machine" | "machine_type" | "granted_at" | "expires_at" | "note" | "source" | "revoked_at">>
  /** persona-fx-machines F15: false for a type-wide grant shown on a machine to someone without type scope. */
  & Partial<Pick<ApiMachineAccessGrant, "can_revoke">>
  & { machine_name: string | null; machine_type_name: string | null; status: AccessStatus };
export type Page<T> = { count: number; next: string | null; previous: string | null; results: T[] };
export type AccessFilters = { machineId?: number; machineTypeId?: number; memberId?: number; status?: AccessStatus | "all"; source?: "migration"; page?: number };
export type GrantInput = { member_ids?: number[]; membership_ids?: number[]; machine_id?: number | null; machine_type_id?: number | null; expires_at?: string | null; note?: string };
export type GrantResult = { granted: MachineAccessGrant[]; failed: MachineAccessGrantFailure[] };
export type Candidate = MachineAccessCandidate;

export const accessKeys = {
  all: (space: number) => ["machine-access", space] as const,
  list: (space: number, filters: AccessFilters) => ["machine-access", space, "list", filters] as const,
  candidates: (space: number, q: string) => ["machine-access", space, "candidates", q] as const,
  mine: (space: number) => ["member", space, "machine-access"] as const,
};

export function listAccess(space: number, filters: AccessFilters) {
  const params = new URLSearchParams({ status: filters.status ?? "live", page: String(filters.page ?? 1) });
  if (filters.machineId) params.set("machine_id", String(filters.machineId));
  if (filters.machineTypeId) params.set("machine_type_id", String(filters.machineTypeId));
  if (filters.memberId) params.set("member_id", String(filters.memberId));
  if (filters.source) params.set("source", filters.source);
  return staffRequest<Page<MachineAccessGrant>>(`/admin/makerspaces/${space}/machine-access?${params}`);
}
export const grantAccess = (space: number, input: GrantInput) =>
  staffRequest<GrantResult>(`/admin/makerspaces/${space}/machine-access`, { method: "POST", body: JSON.stringify(input) });
/** Decision 2137: the reason is required and audited. */
export const revokeAccess = (id: number, reason: string) =>
  staffRequest<MachineAccessGrant>(`/admin/machine-access/${id}/revoke`, { method: "POST", body: JSON.stringify({ reason }) });
export const findCandidates = (space: number, q: string) =>
  staffRequest<MachineAccessCandidates>(`/admin/makerspaces/${space}/machine-access/candidates?q=${encodeURIComponent(q)}`);
export const setOpenToAll = (machineId: number, open: boolean) =>
  staffRequest<OpenAccess>(`/admin/machines/${machineId}/open-access`, { method: "PATCH", body: JSON.stringify({ open_to_all_members: open }) });

export type MyGrant = MemberAccessGrant;
export type MyMachineAccess = Pick<MemberMachineAccess, "grants" | "open_machines"> & Partial<Pick<MemberMachineAccess, "tagged_out_machines" | "required_tests">>;
export const getMyAccess = (space: number) => memberRequest<MyMachineAccess>(`/member/makerspaces/${space}/machine-access`);

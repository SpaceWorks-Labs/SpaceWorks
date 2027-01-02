// Decision 980 (COMP-4): lost and found. Hand-typed like the neighbouring community api module.
import { memberRequest, staffRequest } from "../../../lib/api";
import type { Paginated } from "../../../lib/usePaginatedQuery";

export type LostFoundStatus = "found" | "claimed" | "disposed";
export type StaffItem = {
  id: number; description: string; details: string; found_on: string; found_location: string; status: LostFoundStatus;
  claim_requested_by: number | null; claim_requested_by_name: string; claim_requested_at: string | null; claim_note: string;
  /** Somebody asked for it, even when the claimant is outside this staff member's unit and stays unnamed. */
  claim_pending?: boolean;
  claimed_by: number | null; claimed_by_label: string; claimed_at: string | null; disposed_at: string | null;
  disposal_note: string; created_at: string;
};
export type MemberItem = {
  id: number; description: string; found_on: string; found_location: string; claim_pending: boolean;
  my_claim_pending: boolean;
};
/** A DRF page: 24 rows, the true `count`, and the next/previous links. */
export type Page<T> = Paginated<T>;
export type ItemInput = { description: string; details?: string; found_on?: string; found_location?: string };

const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });
const admin = (id: number) => `/admin/makerspaces/${id}/lost-found`;
const member = (id: number) => `/member/makerspaces/${id}/lost-found`;

export const lostFoundKeys = {
  staff: (id: number, status: string, page = 1) => ["lost-found", id, "staff", status, page] as const,
  all: (id: number) => ["lost-found", id] as const,
  member: (id: number, page = 1) => ["member", "lost-found", id, page] as const,
};

export const lostFoundStaffApi = {
  list: (id: number, status: string, page = 1) => staffRequest<Page<StaffItem>>(`${admin(id)}?status=${status || "all"}&page=${page}`),
  log: (id: number, input: ItemInput) => staffRequest<StaffItem>(admin(id), json("POST", input)),
  handOver: (id: number, itemId: number, input: { claimed_by?: number; claimed_by_name?: string }) =>
    staffRequest<StaffItem>(`${admin(id)}/${itemId}/claim`, json("POST", input)),
  /** Turn a pending claim down: the item stays found and the next member may ask. */
  declineClaim: (id: number, itemId: number) => staffRequest<StaffItem>(`${admin(id)}/${itemId}/claim/decline`, json("POST")),
  dispose: (id: number, itemId: number, note: string) => staffRequest<StaffItem>(`${admin(id)}/${itemId}/dispose`, json("POST", { note })),
};
export const lostFoundMemberApi = {
  list: (id: number, page = 1) => memberRequest<Page<MemberItem>>(`${member(id)}?page=${page}`),
  claim: (id: number, itemId: number, note: string) => memberRequest<MemberItem>(`${member(id)}/${itemId}/claim-request`, json("POST", { note })),
};

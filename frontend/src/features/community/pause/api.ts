// Decision 980 (COMP-4): membership pause (freeze). Hand-typed like the neighbouring community api module.
import { memberRequest, staffRequest } from "../../../lib/api";

import { localDateIn } from "../../../lib/format";

export type MembershipPause = {
  id: number; membership: number; member_name: string; status: "active" | "resumed"; starts_at: string; resume_at: string;
  resumed_at: string | null; shifted_seconds: number | null; reason: string; requested_by_member: boolean;
};
export type MyPauseState = { pause: MembershipPause | null; can_start: boolean };
export type PauseInput = { resume_on: string; reason?: string };

const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

export const pauseKeys = {
  staff: (id: number, page = 1) => ["pauses", id, "staff", page] as const,
  activeFor: (id: number, membership: number) => ["pauses", id, "staff", "active", membership] as const,
  mine: (id: number) => ["member", "pause", id] as const,
};

export const pauseStaffApi = {
  list: (id: number, page = 1) => staffRequest<{ count: number; next?: string | null; previous?: string | null; results: MembershipPause[] }>(`/admin/makerspaces/${id}/membership-pauses?page=${page}`),
  activeFor: (id: number, membership: number) => staffRequest<{ results: MembershipPause[] }>(`/admin/makerspaces/${id}/membership-pauses?status=active&membership=${membership}`),
  start: (id: number, membershipId: number, input: PauseInput) =>
    staffRequest<MembershipPause>(`/admin/makerspaces/${id}/memberships/${membershipId}/pause`, json("POST", input)),
  resume: (id: number, membershipId: number) =>
    staffRequest<MembershipPause>(`/admin/makerspaces/${id}/memberships/${membershipId}/pause`, json("DELETE")),
};
export const pauseMemberApi = {
  mine: (id: number) => memberRequest<MyPauseState>(`/member/makerspaces/${id}/membership-pause`),
  start: (id: number, input: PauseInput) => memberRequest<MembershipPause>(`/member/makerspaces/${id}/membership-pause`, json("POST", input)),
  resume: (id: number) => memberRequest<MembershipPause>(`/member/makerspaces/${id}/membership-pause`, json("DELETE")),
};

/** The earliest resume day the form offers: tomorrow, as `YYYY-MM-DD`. The server decides in the space's own calendar. */
export function tomorrowInput(now: Date = new Date(), timeZone?: string): string {
  const [year, month, day] = localDateIn(timeZone, now).split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + 1)).toISOString().slice(0, 10);
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { memberRequest } from "../../lib/api";
import { myProjectsKey } from "./api";

/** Hand-typed from showcase_teammate_consent.notices (decision 987). Names are display names only. */
export type ProjectInviteNotice = { project_id: number; title: string; invited_by: number | null; invited_by_name: string; created_at: string };
export type ProjectAddedNotice = { project_id: number; title: string; added_by: number | null; added_by_name: string; added_at: string };
export type TeammateBlockNotice = { owner_id: number; owner_name: string; created_at: string };
export type ProjectNotices = { invites: ProjectInviteNotice[]; added: ProjectAddedNotice[]; blocks: TeammateBlockNotice[] };

const ROOT = "/member/project-notices";
/** Keyed by the signed-in account id so a switched account never sees another person's notices from cache. */
export const projectNoticesKey = (selfId: number | null) => ["member", "project-notices", selfId] as const;

export function useProjectNotices(selfId: number | null) {
  return useQuery({
    queryKey: projectNoticesKey(selfId),
    queryFn: () => memberRequest<ProjectNotices>(ROOT),
    enabled: selfId !== null, retry: false,
  });
}

/** The navigation badge: invitations waiting plus projects I was added to and have not seen (account-level, so no space id). */
export const projectNoticeCountKey = ["member", "project-notices", "count"] as const;
export function useProjectNoticeCount(enabled: boolean) {
  return useQuery({
    queryKey: projectNoticeCountKey,
    // The cache keeps the server's own answer; the badge number is a projection of it (select).
    queryFn: () => memberRequest<ProjectNotices>(ROOT),
    select: (rows) => (rows.invites?.length ?? 0) + (rows.added?.length ?? 0),
    enabled, retry: false, staleTime: 60_000,
  });
}

/** Every notice write refreshes the notices and the project list (accepting or leaving changes which projects are mine). */
export function useNoticeMutation<V>(selfId: number | null, run: (variables: V) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: run,
    onSuccess: () => Promise.all([
      client.invalidateQueries({ queryKey: projectNoticesKey(selfId) }),
      client.invalidateQueries({ queryKey: projectNoticeCountKey }),
      client.invalidateQueries({ queryKey: myProjectsKey }),
    ]),
  });
}

export const markNoticesSeen = () => memberRequest<void>(ROOT, { method: "POST" });
export const acceptInvite = (projectId: number) => memberRequest<void>(`${ROOT}/invites/${projectId}`, { method: "POST" });
export const declineInvite = (projectId: number) => memberRequest<void>(`${ROOT}/invites/${projectId}`, { method: "DELETE" });
export const liftBlock = (ownerId: number) => memberRequest<void>(`${ROOT}/blocks/${ownerId}`, { method: "DELETE" });

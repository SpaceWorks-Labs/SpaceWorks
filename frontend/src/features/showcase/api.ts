import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ph, t } from "@lingui/core/macro";

import { memberRequest, staffRequest } from "../../lib/api";
import { ownProfileKey } from "../profile/edit/profileEditApi";
import type { Page, ProjectDraft, ProjectPerson, ShowcaseProject, SkillDirectoryPage } from "./types";
import { uploadToStorage } from "../../lib/storageUpload";

export const myProjectsKey = ["member", "projects"] as const;
const ROOT = "/member/projects";
const json = (body: unknown) => JSON.stringify(body);
const qs = (params: Record<string, string | number | undefined>) => {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => { if (value !== undefined && value !== "") search.set(key, String(value)); });
  const text = search.toString();
  return text ? `?${text}` : "";
};

/** What the form sends. Empty dates become null, blank link rows are dropped, tags are already trimmed. */
export function draftBody(draft: ProjectDraft, includePublication = true) {
  return {
    title: draft.title.trim(), subtitle: draft.subtitle.trim(), description: draft.description, tags: draft.tags,
    links: draft.links.filter(link => link.label.trim() && link.url.trim()).map(link => ({ label: link.label.trim(), url: link.url.trim() })),
    ...(includePublication ? { public_visible: draft.public_visible } : {}), status: draft.status,
    started_on: draft.started_on || null, finished_on: draft.finished_on || null,
  };
}

/** Every page (at most 50 projects, 24 a page): the editor lists them all. */
export function useMyProjects() {
  return useQuery({
    queryKey: myProjectsKey,
    queryFn: async () => {
      const rows: ShowcaseProject[] = [];
      for (let page = 1; page <= 10; page += 1) {
        const data = await memberRequest<Page<ShowcaseProject>>(`${ROOT}${qs({ page })}`);
        rows.push(...data.results);
        if (!data.next) break;
      }
      return rows;
    },
    retry: false,
  });
}

/** One mutation hook for every project write; each refreshes the list and the profile (a project shows on both). */
export function useProjectMutation<V>(run: (variables: V) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: run,
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: myProjectsKey }), client.invalidateQueries({ queryKey: ownProfileKey }),
      client.invalidateQueries({ queryKey: ["member", "showcase"] })]),
  });
}

export const createProject = (draft: ProjectDraft) => memberRequest<ShowcaseProject>(ROOT, { method: "POST", body: json(draftBody(draft)) });
export const updateProject = ({ id, draft, includePublication }: { id: number; draft: ProjectDraft; includePublication?: boolean }) =>
  memberRequest<ShowcaseProject>(`${ROOT}/${id}`, { method: "PATCH", body: json(draftBody(draft, includePublication)) });
export const deleteProject = (id: number) => memberRequest<void>(`${ROOT}/${id}`, { method: "DELETE" });
export const addTeammate = ({ id, accountId }: { id: number; accountId: number }) =>
  memberRequest<ShowcaseProject>(`${ROOT}/${id}/teammates`, { method: "POST", body: json({ account_id: accountId }) });
export const removeTeammate = ({ id, userId }: { id: number; userId: number }) =>
  memberRequest<ShowcaseProject | void>(`${ROOT}/${id}/teammates/${userId}`, { method: "DELETE" });

type PendingInvite = { id: number; account_id: number; display_name: string; created_at: string };
export function usePendingInvites(projectId: number, selfId: number | null, enabled: boolean) {
  const client = useQueryClient();
  const path = `${ROOT}/${projectId}/invitations`;
  const queryKey = ["member", "project-invitations", selfId, projectId];
  const invites = useQuery({
    queryKey, queryFn: () => memberRequest<PendingInvite[]>(path), enabled, retry: false,
  });
  const refresh = () => client.invalidateQueries({ queryKey });
  const cancel = useMutation({
    mutationFn: (inviteId: number) => memberRequest<void>(`${path}/${inviteId}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  return { invites, cancel, refresh };
}

export const removeGalleryImage = ({ id, imageId }: { id: number; imageId: number }) =>
  memberRequest<ShowcaseProject>(`${ROOT}/${id}/gallery/${imageId}`, { method: "DELETE" });
export const clearBanner = (id: number) => memberRequest<ShowcaseProject>(`${ROOT}/${id}/banner`, { method: "DELETE" });

type Presign = { object_key: string; url: string; fields?: Record<string, string>; method?: string; headers?: Record<string, string> };

/**
 * Uploads through the existing member presign (`POST /member/profile/image`), then attaches the object key to the
 * project as its banner or as a gallery image. The server re-checks size, type and content before attaching.
 */
export async function uploadProjectImage({ id, file, as, caption }: { id: number; file: File; as: "banner" | "gallery"; caption?: string }) {
  const presigned = await memberRequest<Presign>("/member/profile/image", {
    method: "POST", body: json({ content_type: file.type || "application/octet-stream", filename: file.name, size: file.size }),
  });
  if (presigned.method === "PUT") {
    const res = await uploadToStorage(presigned.url, { method: "PUT", body: file, headers: presigned.headers });
    if (!res.ok) throw new Error(t`Storage upload failed (${ph({ status: res.status })})`);
  } else {
    const form = new FormData();
    Object.entries(presigned.fields ?? {}).forEach(([key, value]) => form.append(key, value));
    form.append("file", file);
    const res = await uploadToStorage(presigned.url, { method: "POST", body: form });
    if (!res.ok) throw new Error(t`Storage upload failed (${ph({ status: res.status })})`);
  }
  const body = json({ object_key: presigned.object_key, ...(caption ? { caption } : {}) });
  return as === "banner"
    ? memberRequest<ShowcaseProject>(`${ROOT}/${id}/banner`, { method: "PUT", body })
    : memberRequest<ShowcaseProject>(`${ROOT}/${id}/gallery`, { method: "POST", body });
}

export function useTeammateSearch(query: string) {
  const text = query.trim();
  return useQuery({
    queryKey: ["member", "projects", "teammate-search", text],
    queryFn: () => memberRequest<{ results: ProjectPerson[] }>(`${ROOT}/teammate-search${qs({ q: text })}`),
    enabled: text.length >= 2, retry: false,
  });
}

export type SkillParams = { q: string; skill: string; level: string; page: number };
export function useSkillDirectory(makerspaceId: number, params: SkillParams) {
  return useQuery({
    queryKey: ["member", "showcase", makerspaceId, "skills", params],
    queryFn: () => memberRequest<SkillDirectoryPage>(`/member/makerspaces/${makerspaceId}/skills${qs(params)}`),
    retry: false,
  });
}
export function useSkillSuggestions(makerspaceId: number, q: string) {
  return useQuery({
    queryKey: ["member", "showcase", makerspaceId, "suggestions", q],
    queryFn: () => memberRequest<{ results: string[] }>(`/member/makerspaces/${makerspaceId}/skills/suggestions${qs({ q })}`),
    retry: false,
  });
}
export type GalleryParams = { q: string; tag: string; status: string; page: number };
export function useProjectGallery(makerspaceId: number, params: GalleryParams) {
  return useQuery({
    queryKey: ["member", "showcase", makerspaceId, "projects", params],
    queryFn: () => memberRequest<Page<ShowcaseProject>>(`/member/makerspaces/${makerspaceId}/projects${qs(params)}`),
    placeholderData: (previous, query) => query?.queryKey[2] === makerspaceId ? previous : undefined,
    retry: false,
  });
}

const adminRoot = (makerspaceId: number) => `/admin/makerspaces/${makerspaceId}/showcase`;
export function useStaffSkills(makerspaceId: number, q: string, page: number, enabled = true) {
  return useQuery({
    queryKey: ["staff", "showcase", makerspaceId, "skills", q, page],
    queryFn: () => staffRequest<SkillDirectoryPage>(`${adminRoot(makerspaceId)}/skills${qs({ q, page })}`), retry: false, enabled,
  });
}
export function useStaffProjects(makerspaceId: number, q: string, page: number, enabled = true) {
  return useQuery({
    queryKey: ["staff", "showcase", makerspaceId, "projects", q, page],
    queryFn: () => staffRequest<Page<ShowcaseProject>>(`${adminRoot(makerspaceId)}/projects${qs({ q, page })}`), retry: false, enabled,
  });
}
export type HideTarget = { kind: "skill"; membership_id: number; skill_key: string } | { kind: "project"; project_id: number };
export function useHideReason(makerspaceId: number, hideId?: number) {
  return useQuery({
    queryKey: ["staff", "showcase", makerspaceId, "hide", hideId],
    queryFn: () => staffRequest<{ reason: string }>(`${adminRoot(makerspaceId)}/hides/${hideId}`),
    enabled: hideId !== undefined, retry: false,
  });
}

export function useHideMutations(makerspaceId: number) {
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: ["staff", "showcase", makerspaceId] });
  const hide = useMutation({
    mutationFn: (variables: HideTarget & { reason?: string }) =>
      staffRequest(`${adminRoot(makerspaceId)}/hides`, { method: "POST", body: json(variables) }),
    onSuccess: refresh,
  });
  const restore = useMutation({
    mutationFn: (hideId: number) => staffRequest<void>(`${adminRoot(makerspaceId)}/hides/${hideId}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  return { hide, restore };
}

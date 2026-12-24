// Decision 980 (COMP-4): the space notice board. Hand-typed like the neighbouring community api module.
import { memberRequest, memberRequestBlob, staffRequest, staffRequestBlob, tenantPublicRequest, tenantPublicRequestBlob } from "../../../lib/api";
import type { Paginated } from "../../../lib/usePaginatedQuery";

export type NoticeAudience = "members" | "public";
/** What a member or visitor reads: always a "space notice", never a fact about their own records. */
export type SpaceNotice = {
  id: number; label: "space_notice"; title: string; body: string; link_url: string; link_label: string;
  pinned: boolean; starts_at: string; ends_at: string | null; has_image: boolean; image_alt: string;
};
export type NoticeStatus = "live" | "scheduled" | "ended" | "removed";
export type StaffNotice = Omit<SpaceNotice, "label"> & {
  /** The start/end as the SPACE's own wall clock (`YYYY-MM-DDTHH:MM`), so the form never reads them in the browser's zone. */
  starts_local?: string; ends_local?: string | null;
  audience: NoticeAudience; status: NoticeStatus; removed_at: string | null; announced_at: string | null;
  created_at: string; updated_at: string; created_by_name: string; dismissed_count: number;
  /** The unit it is for (null: the whole space), and whether this staff member may change it (decision 2242). */
  unit?: number | null; unit_name?: string; can_edit?: boolean;
};
export type NoticeInput = {
  title: string; body: string; link_url: string; link_label: string; pinned: boolean; audience: NoticeAudience;
  /** Space wall clock, `YYYY-MM-DDTHH:MM` (no offset); the server reads it in the space's timezone. */
  starts_local?: string; starts_at?: string; ends_local?: string; ends_at?: null;
  /** One unit's members only; null or absent means the whole space. */
  unit?: number | null;
};

const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });
const admin = (id: number) => `/admin/makerspaces/${id}/space-notices`;
const member = (id: number) => `/member/makerspaces/${id}/space-notices`;

export const noticeKeys = {
  staff: (id: number, page = 1) => ["notices", id, "staff", page] as const,
  member: (id: number) => ["member", "notices", id] as const,
  public: (slug: string) => ["public", "notices", slug] as const,
};

export const noticeStaffApi = {
  list: (id: number, page = 1) => staffRequest<Paginated<StaffNotice>>(`${admin(id)}?page=${page}`),
  post: (id: number, input: NoticeInput) => staffRequest<StaffNotice>(admin(id), json("POST", input)),
  edit: (id: number, noticeId: number, input: Partial<NoticeInput>) => staffRequest<StaffNotice>(`${admin(id)}/${noticeId}`, json("PATCH", input)),
  remove: (id: number, noticeId: number) => staffRequest<StaffNotice>(`${admin(id)}/${noticeId}`, json("DELETE")),
  /** The picture goes through the page builder's image pipeline: multipart, converted to WebP, counted in storage. */
  uploadImage: (id: number, noticeId: number, file: File, altText: string) => {
    const data = new FormData(); data.set("file", file); data.set("alt_text", altText);
    return staffRequest<StaffNotice>(`${admin(id)}/${noticeId}/image`, { method: "POST", body: data });
  },
  removeImage: (id: number, noticeId: number) => staffRequest<StaffNotice>(`${admin(id)}/${noticeId}/image`, json("DELETE")),
  image: (id: number, noticeId: number) => staffRequestBlob(`${admin(id)}/${noticeId}/image`),
};
export const noticeMemberApi = {
  list: (id: number) => memberRequest<SpaceNotice[]>(member(id)),
  dismiss: (id: number, noticeId: number) => memberRequest<void>(`${member(id)}/${noticeId}/dismiss`, json("POST")),
  image: (id: number, noticeId: number) => memberRequestBlob(`${member(id)}/${noticeId}/image`),
};
export const publicNotices = (slug: string) => tenantPublicRequest<SpaceNotice[]>(slug, `/public/${encodeURIComponent(slug)}/notices/`);
export const publicNoticeImage = (slug: string, noticeId: number) =>
  tenantPublicRequestBlob(slug, `/public/${encodeURIComponent(slug)}/notices/${noticeId}/image/`);

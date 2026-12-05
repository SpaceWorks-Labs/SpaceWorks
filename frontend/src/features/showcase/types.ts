/** Hand-typed from showcase_serializers.py (decisions 978-982). */
export type ProjectStatus = "in_progress" | "completed" | "paused";
export type ProjectPerson = { account_id?: number; display_name: string; handle: string | null; avatar_url: string | null };
export type ProjectLink = { label: string; url: string };
export type GalleryImage = { id?: number; image_url: string; caption: string };

export type ShowcaseProject = {
  id?: number; title: string; subtitle: string; description: string; tags: string[]; links: ProjectLink[];
  /** Published (true) or a draft (false). */
  public_visible: boolean; status: ProjectStatus; started_on: string | null; finished_on: string | null;
  /** The banner. */
  image_url: string | null; imported?: boolean; gallery: GalleryImage[];
  owner: ProjectPerson | null; teammates: ProjectPerson[]; updated_at?: string; is_owner?: boolean;
  /** Staff lists only. `hide_id` is present on a hidden row so it can be restored. */
  hidden?: boolean; hide_id?: number;
};

export type Page<T> = { count: number; next: string | null; previous: string | null; results: T[] };
export const PAGE_SIZE = 24;

export type DirectorySkill = { name: string; level: number; key?: string; hidden?: boolean; hide_id?: number };
export type DirectoryMember = { membership_id: number; display_name: string; handle: string | null; avatar_url: string | null; skills: DirectorySkill[] };
export type SkillFacet = { name: string; key: string; members: number; can_teach: number };
export type SkillDirectoryPage = Page<DirectoryMember> & { facets: SkillFacet[] };

export type ProjectDraft = {
  title: string; subtitle: string; description: string; tags: string[]; links: ProjectLink[];
  public_visible: boolean; status: ProjectStatus; started_on: string; finished_on: string;
};
export const emptyDraft = (): ProjectDraft => ({
  title: "", subtitle: "", description: "", tags: [], links: [], public_visible: false, status: "in_progress", started_on: "", finished_on: "",
});

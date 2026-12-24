import type * as Api from "../../generated/api";
export type PageOwner = { kind: "makerspace" | "organization"; id: number };
export type AssetId = number;
export type AccentChoice = Api.AccentChoiceEnum;
export type PageAsset = Api.Asset;
// The serializer validates this discriminator even though its generated input flattens the branches.
export type TeamEntry = Pick<Api.TeamEntry, "id" | "role"> & (
  { kind: "explicit"; display_name: string; url?: string } | { kind: "member"; profile_id: number }
);
// Decision 960 sections. The generated client predates them, so their payloads are typed here.
export type HeroPayload = { title: string; headline: string; subheadline: string; cta_label: string; cta_url: string };
export type LiveCountsPayload = { title: string; show_members: boolean; show_items_available: boolean; show_events_this_month: boolean };
export type ShowcaseItem = { asset_id: number; name: string; caption: string };
export type TimelineEntry = { id: string; when: string; heading: string; body: string };
export type ImageTextPayload = { title: string; asset_id: number | null; image_side: "left" | "right"; markdown: string };
export type DownloadEntry = { id: string; label: string; kind: "asset" | "link"; asset_id?: number; url?: string; public: boolean };
export type SectionPayloads = {
  hero: HeroPayload; live_counts: LiveCountsPayload; card_showcase: { title: string; items: ShowcaseItem[] };
  timeline: { title: string; entries: TimelineEntry[] }; image_text: ImageTextPayload;
  downloads: { title: string; entries: DownloadEntry[] }; video: { title: string; url: string };
  about: Api.About; gallery: Api.Gallery; team: { title: string; entries: TeamEntry[] };
  upcoming_events: Api.Titled; stats: Api.Stats; testimonials: Api.Testimonials; links: Api.Links;
  location: Api.Location; linked_makerspaces: Api.Titled; organization_events: Api.Titled;
  functional_content: Record<string, never>; membership_plans: Api.Titled;
  // Release 2 L18: the opt-in sponsor wall (derived live from the space's public sponsor rows).
  sponsors: Api.Titled;
  shop: Api.Titled;
  // Release 2 (#128 C-36): event pages only; approved crew who opted in, derived live.
  crew: Api.Titled;
};
export type SectionType = keyof SectionPayloads;
export type PageSection = { [K in SectionType]: { id: string; type: K; enabled: boolean; payload: SectionPayloads[K] } }[SectionType];
export type PageDocument = Omit<Api.Document, "sections"> & { sections: PageSection[] };
// Authored documents use a discriminated local form model above; HTTP reads use generated contracts.
export type PageCapabilities = Api.EditorCapabilities;
export type EditorState = Omit<Api.EditorState, "document" | "member_choices"> & { document: PageDocument; member_choices?: import("./TeamMemberPicker").MemberChoice[]; member_choices_cut?: boolean };
export type Collection<T> = Pick<Api.OrganizationSpaceList, "count" | "next" | "previous"> & { results: T[] };
export type SpaceCard = Api.SpaceCard;
export type PublicEventCard = Api.EventCard | Api.ArchiveCard | Api.PublicOrganizationEvent | Api.OrganizationArchiveEvent;
type Row<K extends string, P> = { id: string; type: K; enabled: boolean; payload: P };
export type ExtraPublicSection =
  | Row<"hero", HeroPayload>
  | Row<"live_counts", { title: string; metrics: { key: "members" | "items_available" | "events_this_month"; value: number | null; suppressed: boolean }[] }>
  | Row<"card_showcase", { title: string; items: { url: string | null; alt: string; name: string; caption: string }[] }>
  | Row<"timeline", { title: string; entries: TimelineEntry[] }>
  | Row<"image_text", { title: string; image: { url: string | null; alt: string } | null; image_side: "left" | "right"; markdown: string }>
  | Row<"downloads", { title: string; entries: { id: string; label: string; kind: "asset" | "link"; url: string }[] }>
  | Row<"video", { title: string; embed_url: string }>;
export type PublicPageSection = Api.ProjectedPublicPageSection | import("./PublicSponsorCards").SponsorWallSection | ExtraPublicSection;
export type PublicSectionPayloads = { [K in SectionType]: Extract<PublicPageSection, { type: K }>["payload"] };
export type PublicPageProjection = Api.PublicPageProjection;
export type PreviewProjection = Api.PreviewProjection;
export type HandleResolution = Api.HandleResolution;
export type RevisionMetadata = Api.RevisionMetadata;

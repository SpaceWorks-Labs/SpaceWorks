export type MakerspaceForm = {
  /** Decision 295: chosen once at creation; absent = makerspace. */
  kind?: import("../../../../lib/spaceNoun").SpaceKind;
  organization?: { id: number; name: string } | "new";
  organization_name?: string;
  profile?: Partial<{ timezone: string; country: string; default_currency: string; opening_hours: import("../../makerspaceProfileForm").OpeningHours }>;
  modules?: string[];
  install_profile_id?: number | "";
  name: string;
  public_code: string;
  slug: string;
  location: string;
};


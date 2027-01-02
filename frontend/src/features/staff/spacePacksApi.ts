import { t } from "@lingui/core/macro";
import { staffRequest } from "../../lib/api";
import { agreementBody, type LimitAgreement } from "./units/limitRelease";

export type SpacePack = {
  format: "spaceworks-space-pack";
  version: number;
  configuration: Record<string, unknown>;
  checksum: string;
};
export type PackPreview = {
  base_checksum: string;
  applied: boolean;
  changes: { section: string; key: string; before: unknown; after: unknown }[];
};
export type PackProfile = { id: number; name: string; pack: SpacePack };
type ProfilePage = { count: number; next: string | null; previous: string | null; results: PackProfile[] };

export const exportSpacePack = (id: number) => staffRequest<SpacePack>(`/admin/makerspace/${id}/space-pack`);
export const importSpacePack = (id: number, pack: SpacePack, baseChecksum?: string, confirmStaffLimits?: LimitAgreement) =>
  staffRequest<PackPreview>(`/admin/makerspace/${id}/space-pack`, {
    method: "POST", body: JSON.stringify({ pack, dry_run: !baseChecksum, ...(baseChecksum ? { base_checksum: baseChecksum } : {}),
      ...agreementBody(confirmStaffLimits) }),
  });
export const listPackProfiles = (page = 1) => staffRequest<ProfilePage>(`/admin/space-pack-profiles?page=${page}`);
export const savePackProfile = (name: string, pack: SpacePack) => staffRequest<PackProfile>("/admin/space-pack-profiles", {
  method: "POST", body: JSON.stringify({ name, pack }),
});

/** What a pack section is called on the settings screens; an unknown one stays readable. */
export const packSectionLabel = (section: string) => ({
  modules: t`Modules`, features: t`Features`, settings: t`Space settings`, opening_hours: t`Opening hours`, active_waiver: t`Waiver`,
  loan_policy: t`Loan policy`, membership_plans: t`Membership plans`, admission_policy: t`Joining rules`, booking_rules: t`Booking rules`,
  notification_defaults: t`Notification defaults`, email_mutes: t`Muted emails`, email_templates: t`Email templates`,
  chat_templates: t`Chat templates`, categories: t`Categories`, item_templates: t`Item templates`,
} as Record<string, string>)[section] ?? section.replace(/_/g, " ");

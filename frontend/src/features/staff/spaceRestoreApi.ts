import type { BackupScheduleSpace, SpaceRestore as ApiSpaceRestore, SpaceRestoreStageEnum } from "../../generated/api";
import { staffRequest } from "../../lib/api";
import type { Refine } from "../../lib/wireTypes";
import type { BackupArchive } from "./backupApi";

/** One makerspace rolled back to a restore point (owner decisions #110d, #111 Q5/Q15/Q16). */
export type SpaceRestoreStage = SpaceRestoreStageEnum;
export type FlaggedMoney = { model: string; pk: string; created_at: string; amount: string; currency: string; status: string };
/** One row that stops the restore; `model_name` and `references_name` are the types in plain words. */
export type RestoreBlock = { model: string; pk: string; field: string; references: string; model_name?: string; references_name?: string;
  reason: "other_space" | "append_only" | "protected" | "staff_after_restore_point" | "target_deleted" | "value_taken" | "loan_context"; username?: string };
export type SpaceRestorePreview = {
  snapshot_at: string | null;
  models: Array<{ label: string; name?: string; live: number; archived: number; removed: number; added: number }>;
  totals: { archived_rows: number; live_rows: number; removed_rows: number; added_rows: number };
  memberships: { removed: number; restored: number };
  accounts: { referenced: number; reattributed: number; erased_since: number;
    /** U-D: accounts merged into another since the archive, and where their rows now point. */
    merged_since: number; merged_followed: { account: string; survivor: string }[] };
  money_after_restore_point: FlaggedMoney[];
  /** Money tables the restore leaves alone; `returned` rows were lost live and come back from the backup. */
  money_kept: Array<{ label: string; name?: string; live: number; returned: number }>;
  /** Card designs an organization shares between its spaces; a restore leaves them as they are today. */
  shared_card_designs_kept?: SharedDesign[];
  /** Record types the backup does not contain; their live rows are kept. */
  not_in_backup: Array<{ label: string; name?: string; live: number }>;
  evidence_after_restore_point: number;
  objects: { count: number; bytes: number };
  inbound_relinked: number;
  /** Kept payments whose subject goes, or comes back as it was before the money moved. */
  damaged_files?: { count: number; names: string[]; records?: Array<{ label: string; name: string; count: number; first: string[] }> };
  stations_to_set_up?: number;
  /** Records outside the replaced types that go with what the restore removes. */
  also_deleted?: Array<{ label: string; name: string; count: number }>;
  payments_without_subject: { count: number; rows: Array<{ kind: string; name: string; person: string; amount: string;
    currency: string; status: string; outcome: "removed" | "older" | "refunded" }> };
  seats_reopened: number;
  variants_unlinked: Array<{ pk: number; name: string; held: number }>;
  shop_sales_reapplied: Array<{ pk: number; name: string; backup: number; change: number; after: number; missing: number }>;
  /** Shop items linked or unlinked since the backup: staff count these stock items by hand. */
  shop_counts_to_check: Array<{ pk: number; name: string; items: string[] }>;
  /** Tickets, passes, bookings, memberships and loans ended since; they stay ended although the backup shows them as valid. */
  /** `person` is empty for a guest, whose name is stored sealed. */
  tickets_cancelled: Array<{ pk: number; kind?: string; name: string; person: string }>;
  /** What people removed, switched off, left or gave up since: counted per type, never by person. */
  withdrawals_kept: Withdrawn[];
  /** Nobody could change the settings of the whole space after the restore. */
  no_manager_left: boolean;
  /** Payment providers whose account or keys go back to the backup's: stripe, razorpay, connect. */
  payment_accounts_changed: string[];
  promo_uses_kept: Array<{ pk: number; name: string; backup: number; uses: number; limit: number }>;
  /** Messages that were waiting or being sent at the backup; they come back cancelled. */
  broadcasts_cancelled: Array<{ pk: number; name: string; written_at: string; backup: string; now: string }>;
  /** Per type or field: rows of the backup that needed something deleted since. */
  archive_references_cleared: Record<string, number>;
  archive_rows_skipped: Record<string, number>;
  blocking: RestoreBlock[];
  blocking_count: number;
  blocked: boolean;
};
export type Withdrawn = { label: string; name?: string; count: number };
export type SharedDesign = { name: string; organization: string };
/** `preview`, `progress` and `report` are JSON the API description does not describe further. */
export type SpaceRestore = Refine<Omit<ApiSpaceRestore, "preview_ready_at" | "applied_at">, {
  preview: Partial<SpaceRestorePreview>;
  progress: { step?: string; percent?: number };
  report: { objects_restored?: number; objects_verified?: number; money_after_restore_point?: FlaggedMoney[];
    shared_card_designs_kept?: SharedDesign[]; withdrawals_kept?: Withdrawn[]; no_manager_left?: boolean; payments_without_subject?: SpaceRestorePreview["payments_without_subject"];
    also_deleted?: SpaceRestorePreview["also_deleted"]; files_missing?: number; safety_backup_lacks?: number };
}>;
export type BackupSchedule = {
  automatic_backups_enabled: boolean;
  platform_nightly: string;
  spaces_nightly: string;
  spaces_per_tick: number;
  daily_keep_days: number;
  weekly_keep_weeks: number;
  on_demand_keep_days: number;
  server_restore_key_configured: boolean;
  last_platform_success_at: string | null;
  /** 0 where the file storage keeps versions: a backup does not wait there. */
  upload_pause_minutes?: number;
  /** What a one-space backup stops while it waits. */
  one_space_pause?: "none" | "space" | "server";
  move_pause_minutes?: number;
  /** Spaces the last night did not reach. */
  spaces_missed?: number;
  spaces: Array<{ makerspace_id: number; slug: string; name: string; last_nightly_at: string | null; last_backup_at: string | null } & Pick<BackupScheduleSpace, "not_backed_up_here" | "move_stopped">>;
};

export const ACTIVE_RESTORE_STAGES: SpaceRestoreStage[] = ["requested", "staging", "preview_ready", "applying"];

export const listSpaceBackups = (makerspaceId: number) =>
  staffRequest<BackupArchive[]>(`/admin/makerspace/${makerspaceId}/backups`);
export const requestSpaceBackup = (makerspaceId: number) =>
  staffRequest<BackupArchive>(`/admin/makerspace/${makerspaceId}/backups`, { method: "POST", body: "{}" });
export const listSpaceRestores = (makerspaceId: number) =>
  staffRequest<SpaceRestore[]>(`/admin/makerspace/${makerspaceId}/restores`);
export const startSpaceRestore = (makerspaceId: number, archive: string) =>
  staffRequest<SpaceRestore>(`/admin/makerspace/${makerspaceId}/restores`, { method: "POST", body: JSON.stringify({ archive }) });
export const getSpaceRestore = (restoreId: string) => staffRequest<SpaceRestore>(`/admin/space-restores/${restoreId}`);
export const confirmSpaceRestore = (restoreId: string, confirmSlug: string, withoutMissingFiles = false) =>
  staffRequest<SpaceRestore>(`/admin/space-restores/${restoreId}/confirm`,
    { method: "POST", body: JSON.stringify({ confirm_slug: confirmSlug, without_missing_files: withoutMissingFiles }) });
export const abortSpaceRestore = (restoreId: string) =>
  staffRequest<SpaceRestore>(`/admin/space-restores/${restoreId}/abort`, { method: "POST" });
export const getBackupSchedule = () => staffRequest<BackupSchedule>("/admin/platform/backup-schedule");

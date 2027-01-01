import { staffRequest } from "../../lib/api";

export type BackupArchive = {
  id: string;
  scope: "deployment" | "makerspace";
  makerspace: number | null;
  status: "pending" | "running" | "promoting" | "available" | "failed" | "expired";
  manifest: { snapshot_at?: string; postgres?: { source_server_major?: number } };
  size_bytes: number;
  age_encrypted: boolean;
  failure_detail: string;
  expires_at: string | null;
  created_at: string;
  completed_at: string | null;
  purge_warning: string;
  trigger: "on_demand" | "nightly" | "safety" | "extracted";
  format: string;
  /** A one-space restore point this server can open and restore. */
  restorable_in_app: boolean;
  /** Whole-server backups only: the release that made it, the only one that can restore it ("" when not known). */
  made_with_release?: string;
  /** Whether this server runs that release; null when it can't be told. */
  restores_on_this_release?: boolean | null;
  /** Files the storage had lost when it was made, so the backup does not hold them. */
  files_missing?: number;
  /** Uploads still being checked when it was made: not in it, and not lost. */
  uploads_still_checked?: number;
  /** Set on the last complete backup while all later ones lack files: when it is deleted at the latest. */
  last_complete_until?: string | null;
  /** The command that gets the needed release, when this server runs another one. */
  release_command?: string;
};

export type RestoreOperation = {
  id: string;
  archive: string;
  kind: "rollback_in_place" | "disaster";
  stage: string;
  decision: "pending" | "proceed" | "reset" | "abort";
  restore_diff: {
    snapshot_at?: string;
    tables_compared?: number;
    tables_changed?: number;
    tables?: Array<{ table: string; security_relevant: boolean; noisy: boolean; live: { row_count: number }; archive: { row_count: number }; row_diff?: unknown }>;
  };
  decision_deadline_at: string | null;
  error_detail: string;
  requested_at: string;
};

export type BackupSettings = {
  automatic_backups_enabled: boolean;
  retention_days: number;
  daily_keep_days: number;
  weekly_keep_weeks: number;
  last_scheduled_at: string | null;
  last_success_at: string | null;
  last_error: string;
  /** True until a superadmin confirms that the current key files are copied off the server. */
  key_copy_due?: boolean;
  key_copies?: { kind: string; file: string }[];
  key_copy_confirmed_at?: string | null;
};

/** The read-only "Last backup" line a makerspace's managers see (owner decision #111 Q2). */
export type MakerspaceBackupStatus = { last_backed_up_at: string | null; nightly_backups_enabled: boolean };
export const getMakerspaceBackupStatus = (makerspaceId: number) =>
  staffRequest<MakerspaceBackupStatus>(`/admin/makerspace/${makerspaceId}/backup-status`);
export const listDeploymentBackups = () => staffRequest<BackupArchive[]>("/admin/platform/backups");
export const requestDeploymentBackup = () =>
  staffRequest<BackupArchive>("/admin/platform/backups", { method: "POST", body: "{}" });
export const issueBackupDownload = (archiveId: string) =>
  staffRequest<{ url: string; expires_at: string; purge_warning: string }>(`/admin/backups/${archiveId}/download-url`, { method: "POST" });
export const getBackupSettings = () => staffRequest<BackupSettings>("/admin/platform/backup-settings");
export const updateBackupSettings = (payload: Partial<BackupSettings>) =>
  staffRequest<BackupSettings>("/admin/platform/backup-settings", { method: "PATCH", body: JSON.stringify(payload) });
export const confirmKeyCopy = () =>
  staffRequest<BackupSettings>("/admin/platform/backup-settings", { method: "PATCH", body: JSON.stringify({ confirm_key_copy: true }) });
export const listRestores = () => staffRequest<RestoreOperation[]>("/admin/platform/restores");
export const requestRestore = (archive: string, kind: RestoreOperation["kind"]) =>
  staffRequest<RestoreOperation>("/admin/platform/restores", { method: "POST", body: JSON.stringify({ archive, kind }) });
export const getRestore = (restoreId: string) => staffRequest<RestoreOperation>(`/admin/platform/restores/${restoreId}`);
export const decideRestore = (restoreId: string, decision: "proceed" | "reset" | "abort") =>
  staffRequest<RestoreOperation>(`/admin/platform/restores/${restoreId}/decision`, { method: "POST", body: JSON.stringify({ decision }) });

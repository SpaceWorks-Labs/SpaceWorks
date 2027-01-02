import { plural, t } from "@lingui/core/macro";
import { formatDate } from "../../lib/format";

const humanize = (value: string) => value.replace(/_/g, " ");

/** Translated wording for a backup archive `status`. */
export function backupArchiveStatusLabel(status: string): string {
  switch (status) {
    case "pending": return t`Pending`;
    case "running": return t`Running`;
    case "promoting": return t`Finishing`;
    case "available": return t`Available`;
    case "failed": return t`Failed`;
    case "expired": return t`Expired`;
    default: return humanize(status);
  }
}

/** A backup made without files the storage had lost: complete, with a warning. */
export const filesMissingLabel = (count: number) => plural(count, { one: "Complete, # file missing", other: "Complete, # files missing" });

/** Uploads that were still being checked when the backup was made, so it does not hold them. Not a loss. */
export const uploadsCheckedLabel = (count: number) => plural(count, { one: "# upload was still being checked and is not in it.", other: "# uploads were still being checked and are not in it." });

/** The last backup, or outside copy of one, that holds every file while all later ones lack some: its end date. */
export const lastCompleteLabel = (until: string) => { const date = formatDate(until); return t`The last complete one. Deleted on ${date} at the latest.`; };

/** Translated wording for a one-space restore `stage`. */
export function spaceRestoreStageLabel(stage: string): string {
  switch (stage) {
    case "requested": return t`Requested`;
    case "staging": return t`Preparing preview`;
    case "preview_ready": return t`Preview ready`;
    case "applying": return t`Restoring`;
    case "completed": return t`Completed`;
    case "failed": return t`Failed`;
    case "aborted": return t`Cancelled`;
    default: return humanize(stage);
  }
}

/** Translated wording for a whole-platform restore `stage`. */
export function deploymentRestoreStageLabel(stage: string): string {
  switch (stage) {
    case "requested": return t`Requested`;
    case "claimed": return t`Claimed`;
    case "preflight": return t`Checking`;
    case "quiesced": return t`Paused for your decision`;
    case "db_restoring": return t`Restoring the database`;
    case "objects_restoring": return t`Restoring files`;
    case "validating": return t`Validating`;
    case "completed": return t`Completed`;
    case "restored_quarantined": return t`Restored, held for review`;
    case "rolling_back": return t`Rolling back`;
    case "failed": return t`Failed`;
    case "aborted": return t`Cancelled`;
    default: return humanize(stage);
  }
}

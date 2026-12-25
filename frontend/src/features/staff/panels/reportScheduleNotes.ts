import { t } from "@lingui/core/macro";

/** Why a schedule cannot run, in the words the list shows under "Paused". */
export function pausedReasonText(reason: string): string {
  if (reason === "creator_not_space_staff") {
    return t`It holds names and its owner is not staff of this space. A personal-data window does not cover later runs, so the space's own manager has to take it over.`;
  }
  if (reason === "creator_lacks_action") return t`Its owner can no longer run this report.`;
  if (reason.startsWith("module_disabled") || reason.startsWith("feature_disabled")) {
    return t`This report is switched off for this space.`;
  }
  return t`This report can no longer be scheduled as it is set up.`;
}

/** Why there is no link although a file is kept, and what to do about it. */
export function withheldText(reason: string | undefined): string | null {
  if (reason === "window_needed") return t`This file holds names. Open a personal-data window to download it.`;
  if (reason === "built_with_other_access") {
    return t`This file was built with other access than yours now. Run the schedule again to get your own.`;
  }
  return null;
}

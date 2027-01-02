import { t } from "@lingui/core/macro";

/** Shared copy checks for new surfaces: keep the next action specific and errors plain. */
export const delightTone = {
  get saved() { return t`Saved. You're ready for the next step.`; },
  get retry() { return t`Couldn't save. Try again.`; },
  get unavailable() { return t`This action isn't available. Refresh to see the latest status.`; },
  get conflict() { return t`This changed while you were working. Review the latest version before saving.`; },
} as const;

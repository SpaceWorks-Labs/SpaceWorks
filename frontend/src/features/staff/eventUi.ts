import { t } from "@lingui/core/macro";
import { StructuredApiError } from "../../lib/api";
import { stageReadinessErrorText } from "../events/programmeCommandErrors";

/** The translated sentence for a failed event request. A raw server code never reaches the screen (decision 1103,
 *  F-14); screens that want it for support put `eventErrorCode(error)` in a `data-error-code` attribute. */
export function eventErrorText(error: unknown) {
  if (!(error instanceof Error)) return t`Something went wrong.`;
  // FLOW-EVENTS: the server's capacity refusal has untranslated English and no next step (paid-but-unclaimed seats
  // and live checkout holds now count too).
  if (error instanceof StructuredApiError && error.status === 409 && error.code === "capacity_conflict") {
    return t`Capacity can't go below the places already taken: confirmed registrations, paid seats not yet claimed and checkouts in progress. Raise the number, or wait for those checkouts to finish.`;
  }
  if (error instanceof StructuredApiError && error.status === 400 && error.code === "website_image_limit") {
    return t`This website has reached its image limit. Replace an image or remove unused images and try again.`;
  }
  return stageReadinessErrorText(error) ?? (error.message || t`Something went wrong.`);
}

/** The server's typed refusal code, for a `data-error-code` attribute only (never shown as text). */
export function eventErrorCode(error: unknown): string | undefined {
  return error instanceof StructuredApiError ? error.code : undefined;
}

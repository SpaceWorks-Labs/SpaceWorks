import { ph, t } from "@lingui/core/macro";

import { StructuredApiError } from "../../../../lib/api/errors";
import { entriesPayload, entriesProblem, missingRequired, type EntryValues } from "../../../machine-consumables/entries";
import type { JobConsumables } from "./jobConsumablesApi";
import type { DialogAction } from "./jobActionBody";

/** The actions that carry consumable entries: quote sends estimates, complete and fail send what was used. */
export const CONSUMABLE_ACTIONS: DialogAction[] = ["quote", "complete", "fail"];

type Lookup = { isSuccess: boolean; isError: boolean; error: unknown; fetchStatus: string };
/**
 * Is it known what the member reported? Until then nothing may be completed, failed or quoted: the report would be lost
 * without a word (screens-02b-r2 F1). A 403 or 404 means there is no profile for this person or type, so there is nothing to wait for.
 */
export function consumableLookup(action: DialogAction, lookup: Lookup): "known" | "loading" | "failed" {
  if (!CONSUMABLE_ACTIONS.includes(action)) return "known";
  if (lookup.fetchStatus !== "idle") return "loading";
  if (lookup.isError) return lookup.error instanceof StructuredApiError && [403, 404].includes(lookup.error.status) ? "known" : "failed";
  return lookup.isSuccess ? "known" : "loading";
}

export const activeRows = (data: JobConsumables | undefined) => (data?.profile ?? []).filter(row => row.is_active);

/** The member's unconfirmed reports as form values, so staff confirm or correct them when the job ends (decision 2193). */
export const claimedValues = (data: JobConsumables | undefined): EntryValues => Object.fromEntries(
  (data?.claims ?? []).map(claim => [claim.key, { quantity: String(Number(claim.quantity)), attributes: { ...claim.attributes } }]));

/** Why a dialog action cannot be sent yet because of consumables, or empty. Completing needs every required row recorded, now or earlier. */
export function consumableBlocker(action: DialogAction, data: JobConsumables | undefined, entries: EntryValues): string {
  if (!data || !CONSUMABLE_ACTIONS.includes(action)) return "";
  const rows = activeRows(data);
  const typed = entriesProblem(rows, entries, false);
  if (typed || action !== "complete") return typed;
  const pending = missingRequired(rows.filter(row => data.missing_required.includes(row.key)), entries);
  return pending.length ? t`Record ${ph({ pending: pending.map(row => row.name).join(", ") })} before completing.` : "";
}

export const consumableEntries = (action: DialogAction, data: JobConsumables | undefined, entries: EntryValues) =>
  data && CONSUMABLE_ACTIONS.includes(action) ? entriesPayload(activeRows(data), entries) : [];

import { t } from "@lingui/core/macro";
import { StructuredApiError } from "../../lib/api/errors";

/** Decision 1136 (FLOW-MACH): an allowance edit that would strand held hours or orphan grants is a typed 409. */
export function organizationHoursRefusalText(error: unknown): string | undefined {
  if (!error) return undefined;
  if (!(error instanceof StructuredApiError)) return error instanceof Error ? error.message : t`Something went wrong.`;
  const { held_minutes: held, minimum_allowance_minutes: minimum } = error.body as { held_minutes?: number; minimum_allowance_minutes?: number };
  switch (error.code) {
    case "organization_hours_below_held": {
      if (typeof held !== "number" || typeof minimum !== "number") return t`This allowance is lower than the hours already booked this period. Choose a higher allowance.`;
      const heldHours = Math.round((held / 60) * 100) / 100;
      const minimumHours = Math.round((minimum / 60) * 100) / 100;
      return t`${heldHours} h are already booked this period, so the allowance can't go below ${minimumHours} h. Choose a higher allowance.`;
    }
    case "organization_hours_period_has_grants": return t`Grants or adjustments were already recorded in the current period, so the reset period can't change yet. Keep the period, or change it when the next one starts.`;
  }
  return error.message;
}

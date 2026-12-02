import { plural, t } from "@lingui/core/macro";
import { StructuredApiError } from "../../lib/api/errors";

const count = (value: unknown) => (Array.isArray(value) ? value.length : typeof value === "number" ? value : 0);

/**
 * UI-EDIT-A 1.0.0: FLOW-MACH's typed refusals (decisions 1124, 1131) in plain staff language with the next step.
 * `machine_has_live_work` (retire), `machine_retired` (edit a retired machine) and `space_has_live_bookings`
 * (deactivate a bookable space or re-point its machine). Anything else keeps the error's own message.
 */
export function machineRefusalText(error: unknown): string {
  if (error instanceof StructuredApiError) {
    const body = error.body;
    switch (error.code) {
      case "machine_has_live_work": {
        const bookings = count(body.booking_ids);
        const jobs = count(body.service_request_ids);
        const parts = [
          bookings ? plural(bookings, { one: "# upcoming booking", other: "# upcoming bookings" }) : "",
          jobs ? plural(jobs, { one: "# accepted job", other: "# accepted jobs" }) : "",
        ].filter(Boolean).join(t` and `);
        return parts
          ? t`This machine can't be retired yet. Still waiting on it: ${parts}. Cancel or move them, then retire it.`
          : t`This machine can't be retired yet: upcoming bookings or accepted jobs still need it. Cancel or move them, then retire it.`;
      }
      case "machine_retired": return t`This machine is retired, so it can't be changed. Reactivate it first.`;
      case "space_has_live_bookings": {
        const live = count(body.count) || count(body.booking_ids);
        return live
          ? plural(live, { one: "# upcoming booking still uses this space. Cancel or move it first, then try again.", other: "# upcoming bookings still use this space. Cancel or move them first, then try again." })
          : t`Upcoming bookings still use this space. Cancel or move them first, then try again.`;
      }
    }
  }
  return error instanceof Error ? error.message : "";
}

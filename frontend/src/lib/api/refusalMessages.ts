import { i18n } from "./errorI18n";

// The refusals named by a code alone: hosting quotas and kit counts.

/**
 * Decisions 281/284: a monthly limit the platform operator set refuses only something NEW. Every
 * message says what stopped and what still works (existing charges can always be paid).
 */
export function quotaMessage(code: string): string {
  switch (code) {
    case "event_quota_reached": return i18n._({ id: "api.error.event_quota", message: "This space has created as many events this month as the platform operator allows. Existing events are not affected; new ones can be created again next month, or once the limit is raised." });
    case "booking_quota_reached": return i18n._({ id: "api.error.booking_quota", message: "This space has taken as many bookings this month as the platform operator allows. Existing bookings are not affected; new ones open again next month, or once the limit is raised." });
    case "payment_quota_reached": return i18n._({ id: "api.error.payment_quota", message: "This space has reached its monthly limit for new paid transactions. Charges that already exist can still be paid, online or at the desk." });
    case "notification_quota_exceeded": return i18n._({ id: "api.error.notification_quota", message: "The daily notification limit has been reached. Try again after the allowance resets." });
    case "platform_rail_limit_reached": return i18n._({ id: "api.error.platform_rail_limit", message: "Online payment through the platform is paused for this space until next month. This charge can still be paid at the desk, or online if the space uses its own payment account." });
    case "platform_wallet_limit_reached": return i18n._({ id: "api.error.platform_wallet_limit", message: "This space has added as many wallet passes through the platform this month as it may. Your card still works in the app; try adding it to your wallet again next month." });
    default: return code.endsWith("_quota_reached") || (code.startsWith("platform_") && code.endsWith("_limit_reached"))
      ? i18n._({ id: "api.error.quota_generic", message: "This space has reached a monthly limit set by the platform operator. Nothing that already exists is affected, and existing charges can still be paid." })
      : "";
  }
}

/**
 * DEFECTS-UXA B6: a kit-count refusal (inventory/kit_checklists `KitCountError`) is a 400 whose English detail is the
 * same for every case; its `code` says which. Every kit path (self-checkout, return, kiosk, staff handover) reads it here.
 */
export function kitCountMessage(code?: string): string {
  switch (code) {
    case "kit_checklist_required": return i18n._({ id: "api.error.kit_checklist_required", message: "Count each kit component before you continue." });
    case "kit_count_mismatch": return i18n._({ id: "api.error.kit_count_mismatch", message: "The counts don't match this kit's component list. Count each listed component once and try again." });
    case "kit_count_out_of_range": return i18n._({ id: "api.error.kit_count_out_of_range", message: "A count is more than this kit holds. Check each count against the kit list." });
    case "kit_component_keys_conflict": return i18n._({ id: "api.error.kit_component_keys_conflict", message: "This kit's component list changed. Scan the tool again to load the current list." });
    default: return "";
  }
}

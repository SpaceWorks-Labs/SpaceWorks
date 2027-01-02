import { t } from "@lingui/core/macro";

/** Stored delivery codes in plain words. A code may carry a detail after ":" (an error class, a date). */
const REASONS: Record<string, () => string> = {
  delivery_not_sent_in_time: () => t({ id: "delivery.not_sent_in_time", message: "This message was not sent in time. Send it again if it is still needed." }),
  email_delivery_unexpected: () => t({ id: "delivery.reason.our_side", message: "Our side failed before sending." }),
  email_delivery_unexpected_after_handover: () => t({ id: "delivery.reason.handed_over", message: "The mail service already had this mail when something failed. It may have arrived. Ask the person; if not, start the action again." }),
  email_delivery_failed: () => t({ id: "delivery.reason.mail_failed", message: "The mail service could not send it." }),
  email_acceptance_uncertain: () => t({ id: "delivery.reason.mail_uncertain", message: "The mail service may or may not have taken it. It is not sent again by itself." }),
  email_deferred: () => t({ id: "delivery.reason.waiting", message: "It is waiting and will be sent later." }),
  deferred: () => t({ id: "delivery.reason.waiting", message: "It is waiting and will be sent later." }),
  email_daily_budget_reached: () => t({ id: "delivery.reason.daily_budget", message: "The sending allowance for today is used up." }),
  email_monthly_budget_reached: () => t({ id: "delivery.reason.monthly_budget", message: "The sending allowance for this month is used up." }),
  email_tick_budget_exhausted: () => t({ id: "delivery.reason.waiting", message: "It is waiting and will be sent later." }),
  email_budget_account_policy_changed: () => t({ id: "delivery.reason.account_changed", message: "The mail account settings changed after this mail was written." }),
  email_budget_identity_mismatch: () => t({ id: "delivery.reason.account_changed", message: "The mail account settings changed after this mail was written." }),
  "Daily email limit reached for this space.": () => t({ id: "delivery.reason.space_daily_limit", message: "Daily email limit reached for this space." }),
  "Email is disabled for this makerspace.": () => t({ id: "delivery.reason.email_off", message: "Email is disabled for this makerspace." }),
  platform_email_disabled: () => t({ id: "delivery.reason.platform_email_off", message: "Sending through the platform mail service is off." }),
  email_address_suppressed: () => t({ id: "delivery.reason.suppressed", message: "This address is on the list of addresses that get no mail." }),
  email_member_opted_out: () => t({ id: "delivery.reason.opted_out", message: "The person has turned these messages off." }),
  notification_source_disabled: () => t({ id: "delivery.reason.source_off", message: "These messages are turned off." }),
  notification_disabled_before_release: () => t({ id: "delivery.reason.source_off", message: "These messages are turned off." }),
  space_suspended: () => t({ id: "delivery.reason.space_suspended", message: "The space was suspended." }),
  email_no_retry_content: () => t({ id: "delivery.reason.no_content", message: "The text is no longer stored, so it cannot be sent again." }),
  email_operator_reconciled: () => t({ id: "delivery.reason.reconciled", message: "The operator checked this mail and closed it." }),
  included_in_daily_digest: () => t({ id: "delivery.reason.in_digest", message: "It went out in the daily summary." }),
  superseded_by_delivery: () => t({ id: "delivery.reason.superseded", message: "Another delivery of the same message replaced this one." }),
  expired_before_release: () => t({ id: "delivery.reason.expired", message: "It was out of date before it could be sent." }),
  delivery_timing_unavailable: () => t({ id: "delivery.reason.no_timing", message: "The right time to send it could not be worked out." }),
  delivery_source_no_longer_eligible: () => t({ id: "delivery.reason.not_due", message: "What this message was about no longer applies." }),
  equipment_source_no_longer_eligible: () => t({ id: "delivery.reason.not_due", message: "What this message was about no longer applies." }),
  document_not_authorized: () => t({ id: "delivery.reason.document_refused", message: "The person may no longer get this document." }),
  document_render_failed: () => t({ id: "delivery.reason.document_failed", message: "The document could not be made." }),
  document_size_exceeded: () => t({ id: "delivery.reason.document_large", message: "The document is too large to send." }),
  notification_delivery_failed: () => t({ id: "delivery.reason.channel_failed", message: "The chat service could not take it." }),
  notification_enqueue_failed: () => t({ id: "delivery.reason.not_queued", message: "It could not be put in the sending line." }),
  notification_channel_not_configured: () => t({ id: "delivery.reason.channel_not_set_up", message: "This channel is not set up." }),
  notification_channel_configuration_disabled: () => t({ id: "delivery.reason.channel_off", message: "This channel is turned off." }),
  notification_channel_module_disabled: () => t({ id: "delivery.reason.channel_off", message: "This channel is turned off." }),
  notification_channel_unsupported: () => t({ id: "delivery.reason.channel_unsupported", message: "This channel cannot send this message." }),
  notification_quota_exceeded: () => t({ id: "delivery.reason.channel_quota", message: "The limit for this channel is used up." }),
  notification_destination_inactive: () => t({ id: "delivery.reason.destination_off", message: "The destination is turned off." }),
  notification_destination_foreign: () => t({ id: "delivery.reason.destination_wrong", message: "The destination does not belong to this space." }),
  personal_envelope_required: () => t({ id: "delivery.reason.personal_only", message: "This message goes only to a person, not to a room." }),
};

/** A reason the server wrote in words shows as written; an unknown code gets a general sentence. */
export function deliveryReason(error: string, canRetry = false) {
  const code = REASONS[error] ? error : error.split(":")[0];
  const known = REASONS[code]?.();
  if (known) return canRetry && code === "email_delivery_unexpected"
    ? `${known} ${t({ id: "delivery.reason.send_again", message: "You can send it again." })}` : known;
  return error.includes(" ") ? error
    : t({ id: "delivery.reason.unknown", message: `It was not sent (code: ${{ code: error }}).` });
}

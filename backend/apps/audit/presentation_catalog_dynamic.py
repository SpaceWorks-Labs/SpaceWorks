"""Deny policy for audit call sites whose action or metadata is not a literal.

Any action matching these sets/prefixes always projects ``meta={}`` and no link, even
when another emitter writes the same string with literal metadata: at read time the row
cannot say which call site wrote it. ``presentation_discovery`` keeps this exact.
"""

from apps.audit.constants import (
    PAYMENT_PAID_OFFLINE_ACTION,
    PAYMENT_WAIVED_ACTION,
    REQUEST_CLOSED_WITH_ISSUE_ACTION,
    REQUEST_PARTIALLY_RETURNED_ACTION,
    REQUEST_RETURNED_ACTION,
)

# Literal actions whose metadata is built at runtime somewhere.
NON_LITERAL_META_ACTIONS = frozenset({
    "auth.passkey_registered",
    "auth.passkey_removed",
    "auth.passkey_renamed",
    "event.mentor_help.assigned",
    "event_card.revoked",
    "id_programme.cards_approved",
    "id_programme.cards_reinstated",
    "id_programme.cards_rejected",
    "id_programme.cards_renewed",
    "id_programme.cards_revoked",
    "loan.charge_checked",
    "loan.charge_failed",
    "loan.close_charges_failed",
    "managed_hosting.invoice_created",
    "machine_service.agent_report_applied",
    "machine_service.agent_report_refused",
    "membership.extended",
    "membership.volunteer_hours_logged",
    "organization.invitation_created",
    "payment.refund_recorded",
    "procurement.item_added",
    "shop.refund_requested",
    "space_control.schedule_cancelled",
    "user.access_restored",
    "user.password_reset",
    "user.access_restricted",
    "warranty.document_added",
    "warranty.document_removed",
    "access_token.created",
    "asset.problem_report_triaged",
    "backup.settings_updated",
    "inventory.asset_moved_makerspace",
    "member_card.printed",
    "membership.invitation_claimed",
    "membership.requested",
    "public_tool.checked_out",
    "public_tool.returned",
    "request.item_rejected_at_handover",
    "request.renewed",
    "staff_card.printed",
    "stocktake.adjustments_applied",
    "backup.destination_created",
    "backup.destination_probed",
    "backup.destination_updated",
    "storage.capabilities_verified",
    "evidence.abandoned_upload_deleted",
    "kiosk.online_command_executed",
    "kiosk.operator_lease_issued",
    "kiosk.operator_lease_revoked",
    "kiosk.replay_claimed",
    "kiosk.replay_failed",
    "kiosk.replay_prepared",
    "kiosk.replay_resolved",
    "kiosk.replay_succeeded",
    "kiosk.station_created",
    "kiosk.station_disabled",
    "kiosk.station_pin_failed",
    "kiosk.station_pin_revealed",
    "kiosk.station_pin_rotated",
    "kiosk.station_session_started",
    "kiosk.work_package_issued",

    "audit.signing_key_rotation_aborted",
    "audit.signing_key_rotation_completed",
    "audit.signing_key_rotation_failed",
    "audit.signing_key_rotation_started",
    "data_export.download_url_issued",
    "data_export.downloaded",
    "data_export.requested",
    "email_template.type_reset",
    "email_template.type_updated",
    "encryption.scoped_pii_decrypted",
    "event.series_organizer_deleted",
    "maintenance.logged",
    "makerspace.archived",
    "makerspace.capabilities_changed",
    "makerspace.geofence_updated",
    "makerspace.module_purge_started",
    "makerspace.module_purged",
    "makerspace.purge_started",
    "makerspace.purged",
    "membership.adopted_from_import",
    "notification.recipients_selected",
    "qr.rebound",
    "operations.failure_alerted",
})

# Every constant a resolvable dynamic action (``a if x else b``) can produce.
DYNAMIC_EXACT_ACTIONS = frozenset({
    "container.moved",
    "container.updated",
    "event.reimbursement.deadline_deferred",
    "event.reimbursement.deadline_failed",
    "finance.event_payout.cancelled",
    "finance.event_payout.remainder_closed",
    "payment.refund_dispatch_blocked",
    "report.export_failed",
    "report.export_ready",
    "shop.product_created",
    "shop.product_updated",
    "shop.stock_adjusted",
    "shop.stock_restocked",
    "shop.variant_created",
    "shop.variant_updated",
    "inventory.created",
    "inventory.updated",
    "public_page.updated", "public_page.published", "public_page.unpublished",
    "public_page.handle_claimed", "public_page.handle_released", "public_page.asset_reserved",
    "public_page.asset_uploaded", "public_page.asset_deleted",
    "backup.destination_created",
    "backup.destination_updated",
    "booking.feed_created",
    "booking.feed_rotated",
    "certification.granted",
    "certification.renewed",
    "saved_view.shared",
    "saved_view.unshared",

    "event.calendar_feed_created",
    "event.calendar_feed_rotated",
    "event.collaboration_accepted",
    "event.collaboration_declined",
    "event.collaboration_left",
    "event.series_collaboration_accepted",
    "event.series_collaboration_declined",
    "event.series_collaboration_left",
    "event.series_organizer_created",
    "event.series_organizer_updated",
    "machine_type_pricing.set",
    "machine_type_pricing.updated",
    "member.profile_image_cleared",
    "member.profile_image_updated",
    "membership.approved",
    "membership.joined",
    "notification.preference_updated",
    "notification.unsubscribed",
    "membership.left",
    "membership.revoked",
    "organization.created",
    "organization.link_created",
    "organization.link_updated",
    "organization.updated",
    PAYMENT_PAID_OFFLINE_ACTION,
    "payment.refund_failed",
    "payment.refunded",
    PAYMENT_WAIVED_ACTION,
    "payments.connect_deauthorization_ignored",
    "payments.connect_deauthorized",
    "payments.connect_status_update_ignored",
    "payments.connect_status_updated",
    "qr.tool_created",
    "qr.tool_reused",
    "report_schedule.delivered",
    "report_schedule.failed",
    "warranty.created",
    "warranty.updated",
})

# Reviewed namespaces for call sites that take the action from a parameter, an
# attribute or an f-string (path relative to backend/apps -> denied prefixes).
WRAPPER_SITE_PREFIXES = {
    "managed_hosting/billing_notices.py": ("platform.hosting_invoice_notice",),
    # One line per outcome of an extra-payment refund (`extra_refund_reading.ACTIONS`).
    "managed_hosting/extra_payments.py": (
        "managed_hosting.invoice_extra_payment_refunded", "managed_hosting.invoice_extra_refund_failed",
        "managed_hosting.invoice_extra_refund_partial", "managed_hosting.invoice_extra_refund_reversed",
        "managed_hosting.invoice_extra_refund_seen", "managed_hosting.invoice_extra_refund_unconfirmed",
    ),
    "organizations/authority_notices.py": ("organization.authority_notice_queued",),
    "makerspaces/public_page_services.py": (
        "public_page.updated", "public_page.published", "public_page.unpublished",
        "public_page.handle_claimed", "public_page.handle_released", "public_page.asset_reserved",
        "public_page.asset_uploaded", "public_page.asset_deleted",
    ),
    "devices/services_events.py": ("devices.",),
    "devices/services_adapter_cleanup.py": ("devices.adapter_artifact_purge_failed", "devices.adapter_watch_recording_purge_failed"),
    "events/contributions/sponsor_workflow.py": ("event.programme.sponsor_",),
    "payments/services_refund_cases.py": ("payment.refund_case_",),
    "devices/services_label_events.py": ("devices.",),
    "devices/services_printer_events.py": ("devices.",),
    "devices/services_adapter_jobs.py": ("devices.adapter_job_report_acknowledged",),
    "devices/services_printer_apply.py": ("devices.printer_result_acknowledged",),
    "devices/services_printer_reports.py": ("devices.printer_result_ack_pending", "devices.integration_result_ack_pending"),
    "evidence/services_upload.py": ("evidence.upload_url_issued", "kiosk.evidence_upload_issued"),
    "makerspaces/membership_admission.py": (
        "membership.awaiting_vouches", "membership.awaiting_payment",
        "membership.requested", "membership.vouches_satisfied",
        "membership.canceled", "membership.expired", "membership.revoked",
    ),
    "accounts/audit_events.py": ("auth.",),
    "accounts/services_claim.py": ("member.claim_code_",),
    "admin_api/views_assets.py": ("inventory.asset_needs_fix_",),
    "admin_api/views_makerspace_images.py": ("makerspace.logo_", "makerspace.cover_",),
    "admin_api/views_needs_fix.py": ("inventory.needs_fix_",),
    "bookings/services_bookings.py": ("booking.",),
    "bookings/services_broadcasts.py": ("booking.broadcast.",),
    "encryption/services.py": ("encryption.dek_",),
    "events/services_core.py": ("event.",),
    "events/services_broadcasts.py": ("event.broadcast.",),
    "bookings/services_website.py": ("booking.website_",),
    "events/services_website.py": ("event.website_",),
    "integrations/broadcasts_delivery.py": ("event.broadcast.", "booking.broadcast."),
    "integrations/broadcasts_worker.py": ("event.broadcast.", "booking.broadcast."),
    "hardware_requests/direct_loan_audit.py": ("admin_direct.",),
    "hardware_requests/problem_report_workflow.py": ("item.",),
    "hardware_requests/return_helpers.py": ("item.",),
    "hardware_requests/direct_loan_returns.py": (REQUEST_RETURNED_ACTION, REQUEST_PARTIALLY_RETURNED_ACTION, REQUEST_CLOSED_WITH_ISSUE_ACTION),
    "hardware_requests/self_checkout_returns.py": (REQUEST_RETURNED_ACTION, REQUEST_PARTIALLY_RETURNED_ACTION, REQUEST_CLOSED_WITH_ISSUE_ACTION),
    "hardware_requests/lost_workflow.py": (REQUEST_RETURNED_ACTION, REQUEST_PARTIALLY_RETURNED_ACTION, REQUEST_CLOSED_WITH_ISSUE_ACTION),
    "hardware_requests/return_workflow.py": (
        REQUEST_RETURNED_ACTION,
        REQUEST_PARTIALLY_RETURNED_ACTION,
        REQUEST_CLOSED_WITH_ISSUE_ACTION,
    ),
    "inventory/admin.py": ("inventory.needs_fix_",),
    "inventory/admin_image_uploads.py": (
        "inventory.image_",
        "makerspace.logo_",
        "makerspace.cover_",
    ),
    "machines/service_consumable_pools.py": ("machine_consumable_pool.",),
    "machines/service_metering.py": ("machine_consumable_pool.",),
    "machines/service_workflow_helpers.py": ("machine_service.",),
    "machines/services.py": ("machine.",),
    "machines/sessions_billing.py": ("machine_session.charge_failed", "machine_session.charge_checked_free"),
    "machines/services_consumables.py": ("machine.",),
    "makerspaces/admin_images.py": ("makerspace.logo_", "makerspace.cover_",),
    "makerspaces/membership_verification.py": ("membership.can_",),
    "makerspaces/resource_grants_services.py": ("event.staff_grant_",),
    "payments/connect.py": ("payments.connect_",),
    "tenant_migration/source_gate.py": ("tenant_migration.source_gate_", "tenant_migration.source_pause_ended"),
    "accounts/account_deletion_grants.py": ("event.staff_grant_", "booking.staff_grant_"),
    "integrations/messaging/outcomes.py": ("messaging.delivery_", "messaging.provider_status"),
    "integrations/notification_cutover.py": ("notification.cutover_",),
}

from .presentation_programme_dynamic import EXACT, NON_LITERAL, WRAPPERS
DYNAMIC_EXACT_ACTIONS |= EXACT
NON_LITERAL_META_ACTIONS |= NON_LITERAL
WRAPPER_SITE_PREFIXES.update(WRAPPERS)
from .presentation_l16_dynamic import EXACT as _L16_EXACT, NON_LITERAL as _L16_NON_LITERAL, WRAPPERS as _L16_WRAPPERS
DYNAMIC_EXACT_ACTIONS |= _L16_EXACT
NON_LITERAL_META_ACTIONS |= _L16_NON_LITERAL
WRAPPER_SITE_PREFIXES.update(_L16_WRAPPERS)
from .presentation_r0120_dynamic import EXACT as _R0120_EXACT, NON_LITERAL as _R0120_NON_LITERAL, WRAPPERS as _R0120_WRAPPERS
DYNAMIC_EXACT_ACTIONS |= _R0120_EXACT
NON_LITERAL_META_ACTIONS |= _R0120_NON_LITERAL
WRAPPER_SITE_PREFIXES.update(_R0120_WRAPPERS)
from .presentation_join_dynamic import EXACT as _JOIN_EXACT, NON_LITERAL as _JOIN_NON_LITERAL, WRAPPERS as _JOIN_WRAPPERS
DYNAMIC_EXACT_ACTIONS |= _JOIN_EXACT
NON_LITERAL_META_ACTIONS |= _JOIN_NON_LITERAL
WRAPPER_SITE_PREFIXES.update(_JOIN_WRAPPERS)

DENIED_ACTION_PREFIXES = tuple(
    sorted({prefix for group in WRAPPER_SITE_PREFIXES.values() for prefix in group})
)


def is_denied(action):
    return (
        action in NON_LITERAL_META_ACTIONS
        or action in DYNAMIC_EXACT_ACTIONS
        or str(action).startswith(DENIED_ACTION_PREFIXES)
    )

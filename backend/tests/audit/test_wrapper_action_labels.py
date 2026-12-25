"""Every action written through a helper reads as words in the audit view, never "Unrecognized audit action".

The literal drift guard only sees names written at an ``audit.record`` call. ``wrapper_actions`` follows the helpers,
and each name goes through ``action_label``, the function the audit list, timeline and CSV use. A new helper name
outside the reviewed namespaces fails here. No database.
"""
from apps.audit.presentation import action_label
from apps.audit.presentation_catalog import UNRECOGNIZED_LABEL
from config.locale_resolution import display
from tests.audit.wrapper_actions import followed_actions

# Sites whose name the source does not spell out (a row's state, a table, a view's class attribute), with names each
# one writes. A new such site fails until it is listed here with a name that reads.
UNREAD = {
    ("accounts/account_deletion_grants.py", "revoke_resource_grants"): "event.staff_grant_revoked booking.staff_grant_revoked",
    ("accounts/security_alert_delivery.py", "deliver"): "auth.security_alert_sent auth.security_alert_definite_failure",
    ("accounts/security_alert_delivery.py", "recover"): "auth.security_alert_sent auth.security_alert_definite_failure",
    ("admin_api/views_assets.py", "post"): "inventory.asset_needs_fix_repair inventory.asset_needs_fix_scrap",
    ("admin_api/views_needs_fix.py", "post"): "inventory.needs_fix_repair inventory.needs_fix_scrap",
    ("bookings/views_broadcasts.py", "post"): "booking.broadcast.queued booking.broadcast.cancelled",
    ("card_designs/image_adapter/provider.py", "save"): "image_adapter.saved image_adapter.rotated image_adapter.removed image_adapter.platform_switch",
    ("card_designs/wallet/credential_service.py", "save"): "wallet_pass.credentials_rotated wallet_pass.credentials_removed wallet_pass.credentials_platform_switch",
    ("devices/services_enrollment.py", "complete_enrollment"): "devices.enrolled devices.rotated",
    ("devices/services_enrollment.py", "open_enrollment"): "devices.enrollment_created devices.rotation_started",
    ("devices/services_identity.py", "create_device"): "devices.created",
    ("devices/services_identity.py", "revoke_device"): "devices.revoked",
    ("devices/services_identity.py", "update_device"): "devices.updated",
    ("devices/services_label_results.py", "_store_result"): "devices.label_command_failed",
    ("devices/services_offline.py", "_scan_tenant"): "devices.offline_detected",
    ("devices/services_offline.py", "record_activity_locked"): "devices.recovered",
    ("devices/services_requests.py", "record_heartbeat"): "devices.heartbeat_received",
    ("events/certificates/seed_installation.py", "install_to_event"): "event.badge_design_saved event.certificate_template_saved",
    ("events/contributions/sponsor_workflow.py", "mutate"): "event.programme.sponsor_deleted",
    ("events/hackathons/admission_decisions.py", "finish_batch"): "event.hackathon.decisions_staged",
    ("events/hackathons/review_workflow.py", "submit"): "event.hackathon.review_assigned",
    ("events/judging/round_workflow.py", "run"): "event.programme.round_mode_changed",
    ("events/judging/scoring_workflow.py", "run"): "event.programme.judge_recuse",
    ("events/machine_use_services.py", "manage"): "machine_event.cleared machine_event.changed",
    ("events/programme/broadcast_schedule.py", "release_due"): "event.broadcast.queued",
    ("events/programme_charges.py", "close_all"): "event.submission.fee_closed event.team.payment_closed",
    ("events/services_calendar_feeds.py", "issue_or_rotate_feed"): "event.calendar_feed_created event.calendar_feed_rotated",
    ("events/staged_forms/transactions.py", "audit"): "event.stage_form.configured event.stage_file.uploaded",
    ("events/views_broadcasts.py", "post"): "event.broadcast.queued event.broadcast.cancelled",
    ("hardware_requests/direct_loan_return_details.py", "apply_asset_outcomes"): "asset.returned asset.damaged asset.lost",
    ("hardware_requests/direct_loan_returns.py", "return_direct_loan"): "request.returned request.partially_returned",
    ("hardware_requests/lost_workflow.py", "declare_lost"): "request.returned request.closed_with_issue",
    ("hardware_requests/return_helpers.py", "_flip_asset_links"): "asset.returned",
    ("hardware_requests/return_helpers.py", "_flip_exact_asset_links"): "asset.returned asset.damaged asset.lost",
    ("hardware_requests/return_workflow.py", "return_items"): "request.returned request.partially_returned",
    ("hardware_requests/self_checkout_returns.py", "return_tool"): "request.returned request.partially_returned",
    ("integrations/broadcasts_delivery.py", "finished"): "event.broadcast.delivery_sent booking.broadcast.delivery_failed",
    ("machines/consumable_profile_services.py", "remove"): "machine_type_consumable.deactivated machine_type_consumable.deleted",
    ("machines/service_consumable_pools.py", "_apply"): "machine_consumable_pool.reserve machine_consumable_pool.retire",
    ("maintenance/repairs/views_issues.py", "<module>"): "repair.visit_logged repair.remark_logged repair.parts_used repair.parts_needed",
    ("makerspaces/admin_images.py", "_finish_image_clears"): "makerspace.logo_cleared makerspace.cover_cleared",
    ("makerspaces/admin_images.py", "_finish_image_uploads"): "makerspace.logo_attached makerspace.cover_attached",
    ("organizations/services_review.py", "decide"): "organization.review_approve",
    ("payments/services_connect_webhooks.py", "_apply_account_event"): "payments.connect_deauthorized payments.connect_status_updated",
}


def _unrecognized(names):
    unread_label = display(UNRECOGNIZED_LABEL)
    return sorted(name for name in names if action_label(name) == unread_label)


def test_every_action_written_through_a_helper_reads_as_words():
    emitted, unread = followed_actions()
    # The walk still follows the helpers: without these the checks below would pass on nothing.
    assert {"booking.approved", "auth.login_succeeded", "member.phone_verified", "machine_service.started"} <= set(emitted)
    assert _unrecognized(emitted) == []
    assert {(path, function) for path, function, _expression in unread} == set(UNREAD)
    assert _unrecognized(name for names in UNREAD.values() for name in names.split()) == []
    assert _unrecognized(["made_up.action"]) == ["made_up.action"]

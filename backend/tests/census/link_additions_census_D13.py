"""Round-2 reviewed additions: wrappers, aliases, ownerless capabilities and registries."""
ADDITIONAL_GATE_IDS = """
accounts>feature:staff.invitations admin_api>feature:billing.plan_sac
devices>machine_service devices>machines devices>qr_print_batches
admin_api>feature:inventory.consumables admin_api>feature:machines.time_booking
admin_api>feature:membership.import admin_api>feature:membership.units
admin_api>feature:notifications.delegated_recipients boxes>feature:inventory.self_checkout
card_designs>feature:cards.photo_cutout card_designs>feature:events.badge_designer
card_designs>feature:events.id_cards card_designs>feature:events.role_badges
card_designs>feature:events.ticket_designs card_designs>feature:membership.guest_passes
card_designs>feature:membership.id_programmes card_designs>feature:membership.staff_cards
card_designs>feature:membership.units devices>feature:inventory.self_checkout
events>feature:machines.time_booking events>feature:reports.event_exports events>feature:reports.event_pdf
hardware_requests>feature:inventory.consumables hardware_requests>feature:inventory.contact_self_checkout
hardware_requests>feature:inventory.self_checkout hardware_requests>feature:inventory.kiosk
hardware_requests>evidence_uploads hardware_requests>scanner
integrations>feature:events.organization_sender inventory>feature:finance.donations
inventory>feature:inventory.consumables inventory>feature:membership.public_plans
machines>feature:machines.maintenance makerspaces>feature:finance.donations
makerspaces>feature:inventory.kiosk makerspaces>feature:presence.geofence
makerspaces>feature:public_site.closed_notice operations>feature:charges.enabled
operations>feature:events.event_saved_views operations>feature:finance.donations operations>feature:legal.space_pages
payments>feature:billing.capture_flags payments>feature:billing.documents payments>feature:billing.fy_receipts
payments>feature:billing.maker_checker payments>feature:billing.offline_claims payments>feature:billing.pay_links
payments>feature:billing.plan_sac payments>feature:billing.tax payments>feature:charges.discounts
payments>feature:charges.enabled payments>feature:charges.pricing payments>feature:finance.donations
payments>feature:finance.ledger payments>feature:finance.recurring_donations payments>feature:finance.sponsors
payments>feature:finance.tax_exempt_receipts payments>feature:membership.units presence>feature:presence.geofence
shop>feature:billing.maker_checker shop>feature:inventory.consumables
card_designs>feature:membership.card_desk_print card_designs>feature:membership.card_numbering
card_designs>feature:membership.staff_cards_auto_issue card_designs>feature:membership.title_card_reissue
events>feature:charges.price_drop_refunds events>feature:machines.maintenance
hardware_requests>feature:charges.pricing inventory>feature:machines.job_requests
machines>feature:machines.tobuy operations>feature:inventory.consumables
payments>feature:charges.price_drop_refunds procurement>feature:inventory.vendors
shop>feature:inventory.tobuy warranty>feature:inventory.vendors
integrations>event_reimbursements
bookings>notifications events>notifications
makerspaces>sms makerspaces>whatsapp maintenance>sms maintenance>whatsapp
operations>discord operations>mattermost operations>slack operations>sms
operations>telegram operations>webhook operations>whatsapp
organizations>machines organizations>membership
machines>feature:inventory.tobuy
integrations>devices integrations>feature:inventory.tobuy integrations>feature:machines.maintenance
integrations>feature:machines.tobuy integrations>machine_service integrations>machines integrations>membership
integrations>presence integrations>stocktake maintenance>feature:inventory.tobuy maintenance>feature:machines.tobuy
payments>feature:billing.collection_sheet payments>feature:billing.disputes warranty>machine_service
""".split()

from tests.census.round3_links_census_D13 import ROUND3_GATE_IDS

ADDITIONAL_GATE_IDS += ROUND3_GATE_IDS
from tests.census.round4_links_census_D13 import ROUND4_GATE_IDS

ADDITIONAL_GATE_IDS += ROUND4_GATE_IDS
from tests.census.round5_links_census_D13 import ROUND5_GATE_IDS

ADDITIONAL_GATE_IDS += ROUND5_GATE_IDS
from tests.census.round11_links_census_D13 import ROUND11_GATE_IDS

ADDITIONAL_GATE_IDS += ROUND11_GATE_IDS

# Round 17: the requests hub (another lane) reads these capabilities from the operations app.
ADDITIONAL_GATE_IDS += ["operations>feature:billing.offline_claims", "operations>feature:membership.erasure", "operations>feature:events.hackathons",
                        "operations>feature:membership.lifecycle_mail"]

# Round 18: the groupings, quiz, member-answers, lost-and-found, showcase, hold and notice-board lanes.
ADDITIONAL_GATE_IDS += ["admin_api>feature:finance.donations",
                        "admin_api>feature:membership.freeze",
                        "admin_api>feature:membership.grouping_scoped_staff",
                        "admin_api>feature:membership.groupings",
                        "admin_api>feature:membership.hold_requests",
                        "admin_api>feature:membership.join_order",
                        "admin_api>feature:membership.lost_found",
                        "admin_api>feature:membership.quizzes",
                        "admin_api>feature:membership.showcase",
                        "forms_quiz>feature:membership.quizzes",
                        "forms_quiz>membership",
                        "groupings>feature:membership.grouping_scoped_staff",
                        "groupings>feature:membership.groupings",
                        "groupings>membership",
                        "integrations>feature:membership.groupings",
                        "integrations>feature:membership.lifecycle_mail",
                        "makerspaces>feature:notifications.notice_board",
                        "makerspaces>feature:safety.tagout",
                        "member_answers>feature:membership.details_gate_access",
                        "member_answers>feature:membership.member_answers",
                        "member_answers>membership",
                        "operations>feature:membership.lost_found",
                        "operations>feature:membership.quizzes"]

# Round 20: the notification-template source guard (`require_template_source`) reads these programme capabilities.
ADDITIONAL_GATE_IDS += ["integrations>feature:bookings.checkin",
                        "integrations>feature:events.finalists",
                        "integrations>feature:events.hackathons",
                        "integrations>feature:events.mentoring",
                        "integrations>feature:events.peoples_choice",
                        "integrations>feature:events.volunteering"]

LOCKED_WRITES = "tests/census/test_connections_census_D13_write_routes.py::"
LOCKED_MODULE_PROOF = LOCKED_WRITES + "test_locked_writer_module_changes_lock_notice_to_missing_target"
LOCKED_PLEDGE_PROOF = LOCKED_WRITES + "test_locked_pledge_checks_recurring_donations_before_lock_notice"
LOCKED_AUTHORITY = ("apps/tenant_migration/locked_request.py", "_check_target_authority")
LOCKED_GATE_READS = {
    # 1290 sweep: _check_target_authority read added by 8463fb254; proof at test_connections_census_D13_write_routes.py::test_locked_writer_module_changes_lock_notice_to_missing_target[asset_units]; guard at backend/apps/tenant_migration/locked_request.py:82
    (*LOCKED_AUTHORITY, "asset_units"): LOCKED_MODULE_PROOF,
    # 1290 sweep: _check_target_authority read added by 8463fb254; proof at test_connections_census_D13_write_routes.py::test_locked_writer_module_changes_lock_notice_to_missing_target[evidence_uploads]; guard at backend/apps/tenant_migration/locked_request.py:89
    (*LOCKED_AUTHORITY, "evidence_uploads"): LOCKED_MODULE_PROOF,
    # 1290 sweep: _check_target_authority read added by 8463fb254; proof at test_connections_census_D13_write_routes.py::test_locked_writer_module_changes_lock_notice_to_missing_target[public_inventory]; guard at backend/apps/tenant_migration/locked_request.py:91
    (*LOCKED_AUTHORITY, "public_inventory"): LOCKED_MODULE_PROOF,
    # 1290 sweep: _check_target_authority read added by 8463fb254; proof at test_connections_census_D13_write_routes.py::test_locked_writer_module_changes_lock_notice_to_missing_target[qr_management]; guard at backend/apps/tenant_migration/locked_request.py:76
    (*LOCKED_AUTHORITY, "qr_management"): LOCKED_MODULE_PROOF,
    # 1290 sweep: _check_target_authority read added by 8463fb254; proof at test_connections_census_D13_write_routes.py::test_locked_writer_module_changes_lock_notice_to_missing_target[staff_admin]; guard at backend/apps/tenant_migration/locked_request.py:79
    (*LOCKED_AUTHORITY, "staff_admin"): LOCKED_MODULE_PROOF,
    # 1290 sweep: _check_target_authority read added by 8463fb254; proof at test_connections_census_D13_write_routes.py::test_locked_writer_module_changes_lock_notice_to_missing_target[stocktake]; guard at backend/apps/tenant_migration/locked_request.py:91
    (*LOCKED_AUTHORITY, "stocktake"): LOCKED_MODULE_PROOF,
    # 1290 sweep: check_route_refusal read added by 8463fb254; proof at test_connections_census_D13_write_routes.py::test_locked_pledge_checks_recurring_donations_before_lock_notice; guard at backend/apps/tenant_migration/locked_targets.py:142
    ("apps/tenant_migration/locked_targets.py", "check_route_refusal", "feature:finance.recurring_donations"):
        LOCKED_PLEDGE_PROOF,
}
ADDITIONAL_GATE_IDS += [f"tenant_migration>{key}" for _, _, key in LOCKED_GATE_READS]
# Lane 5 (593): `reorder_views._makerspace.before_refusal` reads public_inventory then the inventory.tobuy capability; proved by
# `r25h_reorder_hook` in r25_cases_h_census_D13.py (switch answers before the standing-without-action 403).
ADDITIONAL_GATE_IDS += ["inventory>feature:inventory.tobuy"]

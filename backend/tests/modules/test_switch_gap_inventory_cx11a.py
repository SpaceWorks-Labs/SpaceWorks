"""Decision 517: every former CX11A gap has a named executable behavior proof.

These are proof references, not runtime pass claims. The area runner collects the
referenced tests normally; this guard stops their deletion or a missing registry key.
"""
import ast
from pathlib import Path

import pytest

from apps.makerspaces.capabilities import FEATURES

# 57 formerly empty entries, plus the deposit-settlement HTTP sub-gap.
# Mode describes the consumer under test, not whether a registry entry happens to have a URL.
GROUPS = (
    (("cards.photo_cutout", "events.badge_designer", "events.badge_desk_print", "events.role_badges",
      "membership.card_desk_print", "events.wallet_passes", "membership.wallet_passes"),
     "card_designs/test_card_switch_gaps_cx11a.py",
     "test_card_switch_refuses_off_without_dml_and_restores_real_holder_surface", "browser/native object"),
    (("events.accepted_addons", "events.anonymous_feedback", "events.online_delivery", "events.discovery_filters", "events.pay_window"),
     "events/test_event_switch_gap_policies_cx11a.py",
     "test_event_policy_changes_behavior_off_and_restores_stored_configuration", "policy/worker"),
    (("events.account_registration",), "events/test_event_switch_gap_policies_cx11a.py",
     "test_account_registration_policy_changes_the_membership_off_publish_fallback", "publish policy"),
    (("events.gallery_search",), "events/test_event_switch_gap_policies_cx11a.py",
     "test_gallery_search_off_refuses_search_but_preserves_plain_gallery_and_entries", "query policy"),
    (("events.guest_passes",), "events/test_event_switch_gap_policies_cx11a.py",
     "test_guest_pass_worker_off_attempts_no_write_and_restores_the_same_issued_pass", "worker"),
    (("events.api_read",), "apiclients/test_event_read_switch_cycle_cx11a.py",
     "test_event_api_read_switch_gates_signed_read_and_rejects_person_credentials", "HMAC object; browser/native refusal"),
    (("events.calendar_feed", "events.shifts_feed", "events.public_feed"), "events/test_calendar_switch_gaps_cx11a.py",
     "test_calendar_switch_off_preserves_issued_feed_and_restores_seeded_events", "browser/native feed"),
    (("events.embed", "events.short_links", "events.space_insights", "events.event_saved_views", "events.series_passes",
      "events.series_invites", "events.venue_fees", "events.desk_collect"),
     "events/test_event_switch_gap_routes_cx11a.py",
     "test_event_switch_refuses_before_dml_and_restores_seeded_surface", "browser/native object"),
    (("events.deposits",), "events/test_event_switch_gap_routes_cx11a.py",
     "test_deposit_settlement_switch_refuses_before_dml_and_restores_staff_decision", "browser/native settlement command"),
    (("events.organization_audience",), "events/test_organization_audience_switch_cycle_cx11a.py",
     "test_organization_audience_switch_refuses_then_restores_same_organization_member", "admission policy"),
    (("events.prize_claims",), "events/test_prize_switch_session_order_cx11a.py",
     "test_prize_claim_capability_refuses_before_command_receipt_and_restores_verify", "browser/native object"),
    (("events.refund_cancels_tickets",), "events/test_ticketing_switch_policies_cx11a.py",
     "test_refund_ticket_cancellation_policy_refuses_off_and_restores_same_ledger_subject", "refund decision policy"),
    (("events.seat_holds",), "events/test_ticketing_switch_policies_cx11a.py",
     "test_seat_hold_policy_changes_only_the_hold_and_retains_the_order_and_debt", "browser/native order policy"),
    (("events.ticket_designs",), "events/test_ticket_design_switch_projection_cx11a.py",
     "test_ticket_design_switch_hides_only_ticket_design_and_restores_same_design", "browser/native projection"),
    (("events.transfers",), "events/test_ticketing_switch_policies_cx11a.py",
     "test_ticket_transfer_switch_off_refuses_before_dml_and_restores_same_ticket", "browser/native object"),
    (("events.crew_claims", "events.staff_claims"), "modules/test_switch_matrix_objects_rest_0.py",
     "test_object_switch_refuses_without_writes_and_restores_retained_data", "existing CX11B browser/native object shards 0-3"),
    (("membership.broadcasts", "membership.ask_changes", "membership.day_passes", "membership.guest_passes", "membership.minors",
      "membership.volunteer_credit", "membership.register_bulk", "membership.unit_scoped_staff", "membership.public_plans",
      "membership.self_service", "membership.self_export", "membership.join_funnel"),
     "makerspaces/test_membership_switch_gaps_cx11a.py",
     "test_membership_capability_off_refuses_before_dml_and_restores_seeded_surface", "browser/native object"),
    (("membership.application_form", "membership.vouching", "membership.join_contact_fields", "membership.join_photo", "membership.auto_renew"),
     "makerspaces/test_membership_switch_policies_cx11a.py",
     "test_stored_membership_policy_is_inert_off_and_restored_without_writes", "routeless form/renewal policy"),
    (("membership.plan_rules", "membership.member_numbers"), "makerspaces/test_membership_switch_policies_cx11a.py",
     "test_routeless_setting_policy_refuses_changes_off_but_keeps_saved_values", "routeless settings policy"),
    (("membership.insights",), "makerspaces/test_membership_switch_policies_cx11a.py",
     "test_insights_worker_skips_off_and_restores_same_report_schedule", "worker"),
    (("membership.import_sheets", "membership.id_programmes_import_sheets"), "admin_api/test_sheet_switch_cycles_cx11a.py",
     "test_sheet_switch_off_fetches_nothing_and_restores_same_import_target", "browser/native object"),
)


@pytest.mark.parametrize("keys,path,name,mode", GROUPS, ids=[group[0][0] for group in GROUPS])
def test_former_gap_has_live_switches_and_an_executable_proof(keys, path, name, mode):
    assert set(keys) <= set(FEATURES)
    source = (Path(__file__).parents[1] / path).read_text(encoding="utf-8-sig")
    tree = ast.parse(source)
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
    assert mode and function.name.startswith("test_")


def test_all_57_former_gaps_and_the_deposit_http_subgap_have_one_inventory_entry():
    keys = [key for group in GROUPS for key in group[0]]
    assert len(keys) == len(set(keys)) == 58
    from tests.modules.switch_matrix_object_contracts_rest import OPERATIONS, SHARDS, keys_for, object_cases
    for key in ("events.crew_claims", "events.staff_claims"):
        indexes = {index for index, op in enumerate(OPERATIONS) if key in keys_for(op)}
        assert indexes
        assert {(index, key, native) for index in indexes for native in (False, True)} <= {
            case for shard in range(SHARDS) for case in object_cases(shard)}

"""Lane D07-R14D: the 404s the `owned` rows decide are the ones docs/INVARIANTS.md states, and the kind decides what it says."""
from pathlib import Path

import pytest

pytestmark = [pytest.mark.r14d_lane]

INVARIANTS = Path(__file__).resolve().parents[3] / "docs" / "INVARIANTS.md"
RULE = ("A schedule is listed, edited, run or deleted only by its creator or the Space Manager "
        "(`operations/report_schedule_reach.py`, else 404)")


def test_the_report_schedule_reach_rule_is_stated_verbatim_in_invariants():
    assert " ".join(RULE.split()) in " ".join(INVARIANTS.read_text(encoding="utf-8").split())


def test_the_owned_kind_decides_each_role_from_its_markers():
    from tests.census.adapters.d07_authority import ADMITTED, FILTERED, HIDDEN, REFUSED, verdict
    judge = frozenset({("owned", frozenset({"manage_events"}))})
    assert verdict(judge, "space_manager", frozenset({"manage_events", "view_audit"})) == ADMITTED
    assert verdict(judge, "event_manager", frozenset({"manage_events"})) == HIDDEN  # a gate-passing stranger
    assert verdict(judge, "booking_manager", frozenset({"manage_bookings"})) == REFUSED  # fails the gate first
    assert verdict(judge, "member", frozenset()) == REFUSED
    first = frozenset({("owned", frozenset({"owner_first", "manage_members"}))})
    assert verdict(first, "booking_manager", frozenset({"manage_bookings"})) == HIDDEN  # ownership before the gate
    listing = frozenset({("owned", frozenset({"any_of", "refuse_handout", "empty_others", "view_audit", "view_inventory"}))})
    handover = frozenset({"view_inventory", "assign_box", "issue_request", "issue_direct_loan", "return_request",
                          "upload_evidence", "collect_service_request"})
    assert verdict(listing, "handover", handover) == REFUSED  # the counter role holds a listed action but is refused
    assert verdict(listing, "inventory_manager", frozenset({"view_audit", "view_inventory"})) == FILTERED
    assert verdict(frozenset({("owned", frozenset({"empty_others"}))}), "technician", frozenset({"work_repairs"})) == FILTERED
    assert verdict(frozenset({("owned", frozenset())}), "technician", frozenset({"work_repairs"})) == HIDDEN


def test_the_reach_marker_is_rule_1069_a_base_holder_outside_reach_is_404():
    from tests.census.adapters.d07_authority import ADMITTED, HIDDEN, REFUSED, verdict
    row = frozenset({("owned", frozenset({"any_of", "reach=manage_machines", "manage_machines", "manage_bookings"}))})
    assert verdict(row, "machine_manager", frozenset({"manage_machines"})) == ADMITTED
    assert verdict(row, "booking_manager", frozenset({"manage_bookings"})) == HIDDEN
    assert verdict(row, "technician", frozenset({"work_repairs"})) == REFUSED

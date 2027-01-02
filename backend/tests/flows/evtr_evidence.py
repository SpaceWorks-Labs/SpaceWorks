"""EVT-ROLES promotion of the events `roles` and `tenancy` cells (decisions 733, 1069, 1150, 1168, 1169).

Each ``matrix_events*.py`` calls ``apply(EDIT_FLOW_MATRIX)`` at its end (after the states promotions). Rules:
* only a cell that is UNCOVERED (and not a reviewed N/A) is filled; a covered cell is never widened or reordered;
* a cell is filled from the sweep that really exercises the route and only where its observation QUALIFIES:
  - ``test_sweep_events_sub.py`` (real sub-objects): roles need no ``anon``/``machine``/``member`` violation and tenancy no
    ``foreign``/``own`` violation among the reviewed exceptions of ``sweep_events_sub_known.json``;
  - ``test_sweep_events.py`` (the EVT-GAP-A sweep) for the routes frozen in ``sweep_events_sub_carried.json``: anonymous 401,
    plain member 403, machine manager 403, foreign id equal to the missing id (404) and an own manager that is not refused.
    ``test_sweep_events_sub.py::test_carried_citations_still_qualify`` re-checks that list against the live pins;
* ``WRONG`` lists citations that do not exercise the route (a passkey test for the equipment desk, a registry test for the
  refund policy, ...). They are removed from the cell and the sweep citation takes their place where the sweep qualifies.
Not named ``matrix_*`` so the coverage guard does not load it as a registry.
"""
from __future__ import annotations

import json
from pathlib import Path

from .matrix_kit import UNCOVERED

_HERE = Path(__file__).parent
_SUB = "tests/flows/test_sweep_events_sub.py::test_sub_object_route_roles_and_tenancy[%s-%s]"
_OLD_ROLES = "tests/flows/test_sweep_events.py::test_roles_sweep_staff_route[%s-%s]"
_OLD_TEN = "tests/flows/test_sweep_events.py::test_tenancy_sweep_foreign_id_equals_missing_id[%s-%s]"


def _json(name, default):
    try:
        return json.loads((_HERE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


PINS = _json("sweep_events_sub_expected.json", {}).get("pins", {})
KNOWN = {tuple(k.split("|", 2)) for k in _json("sweep_events_sub_known.json", {})}
CARRIED = {cell: {tuple(k) for k in _json("sweep_events_sub_carried.json", {}).get(cell, [])}
           for cell in ("roles", "tenancy")}
_ROLE_INVARIANTS, _TENANCY_INVARIANTS = ("anon", "machine", "member"), ("foreign", "own")

# Citations that do not exercise the route (EVT-ROLES review). {key: {cell: [substring of the node id, ...]}}
WRONG = {
    ("event-equipment-desk", "PATCH"): {"roles": ["passkey", "login_methods", "p3_http_control"],
                                        "tenancy": ["passkey", "reauthentication_boundaries", "flow_staff_matrix"]},
    ("admin-event-booking-replacement", "POST"): {
        "roles": ["c_contract_m1f2", "dashboards_m1f4", "report_role_access"],
        "tenancy": ["booking_feed", "cross_audit_schedule", "grant_discovery_queries"]},
    ("admin-event-check-in-resolve", "POST"): {
        "roles": ["producer_capability_installer", "email_recovery_refusals", "capabilities_behavior"],
        "tenancy": ["security_purpose_fanout", "native_contract_0120", "connections_census_D13"]},
    ("admin-event-check-in-station-rotate", "POST"): {
        "roles": ["defects_593_d07_r2"],
        "tenancy": ["organization_booking_conditions", "canva_holder_values"]},
    ("admin-event-badge-print-receipts", "POST"): {
        "roles": ["test_a_receipt_row_cannot_be_changed_or_deleted"],
        "tenancy": ["test_the_routes_are_404_while_the_desk_switch_is_off"]},
    ("admin-event-registration-list", "POST"): {"roles": ["test_a_restricted_member_cannot_be_registered"]},
    ("admin-event-refund-policy", "POST"): {"roles": ["registry_conditions_246"]},
    ("admin-event-list-create", "POST"): {"roles": ["test_c1_c6_publish_is_once_only"]},
    ("admin-event-staff-grant-detail", "PATCH"): {"roles": ["test_role_label_is_validated_and_patchable"]},
    ("events-programme-admin-programme-publishing", "PATCH"): {"roles": ["test_a_private_event_cannot_be_listed"]},
    ("events-programme-admin-pairwise-next", "POST"): {"roles": ["test_live_command_admission_precedes_every_key_call"]},
    ("member-ticket-claim", "POST"): {"roles": ["test_offsite_jobs", "connections_census_D13_r8_schedules"],
                                      "tenancy": ["test_claims_are_off_by_default_and_404"]},
    ("member-ticket-transfer", "POST"): {"roles": ["test_offers_are_scoped_to_the_space_and_the_shop_roles"]},
    ("member-ticket-change-type", "POST"): {"roles": ["test_type_change_refused_when_not_allowed"]},
    ("member-personal-calendar-feed", "POST"): {"roles": ["walk_in_claim_gaps"],
                                                "tenancy": ["walk_in_claim_gaps", "booking_issue_count"]},
    ("member-event-calendar-feed", "POST"): {"tenancy": ["test_existing_feeds_answer_404_while_their_switch_is_off"]},
    ("member-event-orders", "POST"): {"roles": ["shop_notices_conditions_246"],
                                      "tenancy": ["paid_order_paused_settlement", "shop_notices_conditions_246"]},
    ("public-event-register", "POST"): {"tenancy": ["managed_otp_quota", "honeypot_nor_the_duplicate"]},
    ("events-programme-member-presentation-detail", "PATCH"): {"tenancy": ["photo_source_admission"]},
    ("member-collaborative-event-register", "POST"): {"tenancy": ["lane_g_review_regressions"]},
}


_STATION_ROLES = ("Venue-station route: AllowAny with no user authentication class (views_checkin_station.py); the caller is "
                  "the venue station itself (path token plus station secret or its signed cookie), not a user with a role.")
_STATION_TENANCY = ("Venue-station route: the unguessable path token plus the station secret or signed event/version-bound "
                    "cookie identify exactly one event; the request carries no id of another space to substitute.")
_REDEEM_ROLES = ("Any authenticated, active account may redeem an event staff invite: IsAuthenticated plus active_user "
                 "(views_staff_grants.py), and the invite token in the body is the capability, so no role gates it.")
_REDEEM_TENANCY = ("No object id in the path: the single-use token in the body is the only handle and "
                   "services.redeem_invite resolves it to its own makerspace.")
NA = {("event-staff-invite-redeem", "POST"): {"roles": _REDEEM_ROLES, "tenancy": _REDEEM_TENANCY}}
NA |= {("event-check-in-station-" + name, method): {"roles": _STATION_ROLES, "tenancy": _STATION_TENANCY}
      for name, method in (("session", "POST"), ("session", "DELETE"), ("sync", "POST"), ("badge-receipts", "POST"))}


def _qualifies(key, cell):
    name = f"{key[0]}|{key[1]}"
    if name not in PINS:
        return False
    if cell == "roles" and "machine" not in PINS[name]:
        return False  # a member route is swept for its object invariants only
    invariants = _ROLE_INVARIANTS if cell == "roles" else _TENANCY_INVARIANTS
    return not any((inv, key[0], key[1]) in KNOWN for inv in invariants)


def _citation(key, cell):
    """The sweep node that proves this cell, or None."""
    if _qualifies(key, cell):
        return _SUB % key
    if key in CARRIED[cell]:
        return (_OLD_ROLES if cell == "roles" else _OLD_TEN) % key
    return None


def apply(matrix):
    for key, entry in matrix.items():
        for cell in ("roles", "tenancy"):
            wrong = WRONG.get(key, {}).get(cell)
            if wrong and entry[cell] != UNCOVERED:
                kept = [n for n in entry[cell] if not any(w in n for w in wrong)]
                entry[cell] = kept or UNCOVERED
            if entry[cell] != UNCOVERED or cell in entry["na"]:
                continue
            if cell in NA.get(key, {}):
                entry["na"][cell] = NA[key][cell]
                continue
            node = _citation(key, cell)
            if node:
                entry[cell] = [node]

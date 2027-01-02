"""Drift guard for the source-derived role contracts (D07 round 5, decision 619; runtime UNRUN).

The contracts in derived_role_contracts_census_D07.json come from `adapters/d07_derive.py`, which reads each handler's
real authority call out of the source (stdlib AST). These tests re-derive the table and compare, so a handler that
gains, loses or changes a constant-action authority call turns this red until the JSON is regenerated and reviewed:

    cd backend && python -m tests.census.adapters.d07_derive --write
"""
import importlib
import json

import pytest

pytestmark = [pytest.mark.area_auth, pytest.mark.area_tenancy]


def test_committed_contracts_equal_a_fresh_derivation_from_source():
    from tests.census.adapters import d07_derive as derive
    rows, _gaps = derive.derive()
    fresh = derive.rows_to_json(rows, derive.hand_reviewed())
    committed = json.loads(derive.DATA.read_text(encoding="utf-8"))
    assert committed == fresh, "Handler authority changed: regenerate and review derived_role_contracts_census_D07.json"


def test_derived_contracts_use_real_actions_kinds_and_never_shadow_a_hand_reviewed_row():
    from apps.accounts.rbac_actions import Action
    from tests.census.adapters.d07_authority import REVIEWED_POLICY
    from tests.census.adapters.d07_derived_policy import DERIVED_POLICY
    actions = {value for name, value in vars(Action).items() if name.isupper() and isinstance(value, str)}
    assert DERIVED_POLICY and not DERIVED_POLICY.keys() & REVIEWED_POLICY.keys()
    for key, clauses in DERIVED_POLICY.items():
        assert clauses, key
        for kind, required in clauses:
            assert kind in {"all", "filter", "any", "grant", "machine", "decided_404"}, (key, kind)
            assert required and set(required) <= actions, (key, required)


def test_derived_contracts_name_importable_classes_with_that_verb():
    from tests.census.adapters.d07_derived_policy import DERIVED_POLICY
    for (path, verb), _clauses in DERIVED_POLICY.items():
        module, _, name = path.rpartition(".")
        cls = getattr(importlib.import_module(module), name, None)
        assert cls is not None, f"derived contract names a class that no longer exists: {path}"
        assert callable(getattr(cls, verb.lower(), None)), f"{path} has no {verb} handler any more"


def test_the_deriver_agrees_with_every_hand_reviewed_action_it_also_classifies():
    """Independent cross-check: where the hand-reviewed rows and the source derivation both speak, the actions overlap."""
    from tests.census.adapters import d07_derive as derive
    from tests.census.adapters.d07_authority import REVIEWED_POLICY
    rows, _gaps = derive.derive()
    both, disagreements = _compare(REVIEWED_POLICY, rows)
    assert both, "the deriver classified none of the hand-reviewed rows"
    assert not disagreements, disagreements


def _compare(reviewed, rows):
    """(the rows both sides classify, those whose actions have nothing in common)."""
    # The cut-out views dispatch on `self.kind` (`_StaffCutoutView.card`): the early-return branch hands the event card to
    # `EventCardStaffPhotoView.card_for` (event authority, reviewed `grant manage_events`), and the source deriver can only
    # follow the unconditional fall-through, which is the staff-card branch. Its row for the event card is therefore not a
    # statement about that view, and the hand-reviewed row stays the authority (R9 lane A shard 02).
    # The member's own export: `create_subject_export` asks `manage_members` only on the branch for a file staff prepare
    # (`prepared_by`), which `SubjectExportListView.post` never passes, so that route is the caller's own (`self`).
    kind_dispatched = {("apps.card_designs.views_cutout.EventIdCardCutoutView", "POST"),
                       ("apps.data_export.subject_views.SubjectExportListView", "POST")}
    both = [key for key in reviewed if key in rows and key not in kind_dispatched]
    disagreements = []
    for key in both:
        hand = {action for _kind, actions in reviewed[key] for action in actions}
        derived = {action for _kind, actions in rows[key] for action in actions}
        if not hand & derived:
            disagreements.append((key, hand, derived))
    return both, disagreements


def test_a_manage_members_route_reviewed_as_its_own_callers_is_still_caught():
    from tests.census.adapters import d07_derive as derive
    rows, _gaps = derive.derive()
    key = ("apps.admin_api.views_member_privacy_requests.MemberDataExportView", "POST")
    _both, disagreements = _compare({key: (("self", ()),)}, rows)
    assert [found[0] for found in disagreements] == [key]


def test_named_gaps_carry_their_fact_and_never_overlap_a_contract():
    from tests.census.adapters import d07_derive as derive
    rows, gaps = derive.derive()
    assert gaps and not rows.keys() & gaps.keys()
    assert all(facts and all(isinstance(fact, str) and fact for fact in facts) for facts in gaps.values())


def test_the_deriver_follows_relative_imports_module_aliases_and_the_593_gate():
    """Round 8: `gate_local_action` is a constant-action gate, `alias.func()` and relative imports are followed."""
    from tests.census.adapters import d07_derive as derive
    rows, _gaps = derive.derive()
    key = ("apps.devices.views_adapter_admin_more.AdapterPoseListView", "PUT")  # locate.save_pose -> scoped_adapter
    assert ("all", ("manage_devices",)) in rows[key]


def test_the_deriver_understands_resource_grant_machine_default_and_super_gates():
    """Close round 2: event/booking grant gates, per-machine tiers, `action=` defaults and `super().verb()` are followed."""
    from tests.census.adapters import d07_derive as derive
    rows, _gaps = derive.derive()
    assert ("grant", ("manage_events",)) in rows[("apps.events.views_admin_organizers.EventOrganizerView", "PUT")]
    assert any(kind == "machine" for clauses in rows.values() for kind, _a in clauses)
    assert any(kind == "grant" and actions == ("manage_bookings",) for clauses in rows.values() for kind, actions in clauses)


def test_any_grant_and_machine_clauses_are_checked_by_the_recorded_calls_and_the_role_matrix():
    from tests.census.adapters.d07_authority import ADMITTED, REFUSED, satisfied, verdict
    observed = frozenset({("all", frozenset({"manage_events"}))})
    assert satisfied(("grant", frozenset({"manage_events"})), observed)
    assert satisfied(("any", frozenset({"manage_events", "view_audit"})), observed)
    assert not satisfied(("machine", frozenset({"manage_machines"})), observed)
    assert not satisfied(("any", frozenset({"view_audit"})), observed)
    clauses = frozenset({("any", frozenset({"manage_events", "view_audit"}))})
    assert verdict(clauses, "x", frozenset({"view_audit"})) == ADMITTED
    assert verdict(clauses, "x", frozenset({"edit_inventory"})) == REFUSED


def test_the_deriver_inlines_any_of_finders_flag_guards_and_deny_local_without_loading_every_ast():
    """Round 3 of the close: `read_action(...) is None`, `record and not may_record(...)` and `deny_local(...)` are
    understood; the source index is lazy (a module's AST is built on first use and trimmed between classes)."""
    from tests.census.adapters import d07_derive as derive
    from tests.census.adapters.d07_derive_source import source
    rows, _gaps = derive.derive()
    gift = rows[("apps.payments.donations.views_staff.DonationActionView", "POST")]
    assert ("any", ("manage_donations", "view_finance")) in gift
    assert ("any", ("manage_donations", "record_payment")) in gift  # `record=True` switches the second refusal on
    listing = rows[("apps.payments.donations.views_staff.DonationListView", "GET")]
    assert ("any", ("manage_donations", "record_payment")) not in listing  # `record=False` leaves it off
    src = source()
    assert len(src.resident) <= src.KEEP + 80, "trim() must bound the resident ASTs"
    assert ("apps.accounts.rbac_actions", "Action") in src.classes and "apps.accounts.rbac" in src.modules


def test_a_visibility_widening_helper_is_never_recorded_as_a_filter():
    """Close round 4: `scope_by_visibility_or_action` only widens local visibility (its can() is the gate; the runtime
    recorder skips it too), so the donation staff views carry their `any` gates and no `filter manage_donations`."""
    from tests.census.adapters import d07_derive as derive
    rows, _gaps = derive.derive()
    clauses = rows[("apps.payments.donations.views_staff.DonationListView", "GET")]
    assert ("any", ("manage_donations", "view_finance")) in clauses
    assert not any(kind == "filter" for kind, _actions in clauses)

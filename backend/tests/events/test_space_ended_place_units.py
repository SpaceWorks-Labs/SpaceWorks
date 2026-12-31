"""A paid place the space takes away while no refund policy is set (decision 2396). No database.

The space offers the whole rest once and staff decide it; a person who gives the place up is offered
nothing without a policy, as before. The ledger is the one of `test_b14_r7_still_owed_units`.
"""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.audit.models import AuditLog
from apps.events.orders_refunds import policy_share
from apps.events.registration_decision_money import who_ended
from tests.events.test_b14_r7_still_owed_units import ROWS, World, expected

CHARGES = [pytest.param(charges, all_back, half_back, id=name) for name, charges, all_back, half_back in ROWS]


@pytest.mark.parametrize(("charges", "all_back", "_half"), CHARGES)
def test_without_a_policy_the_space_offers_the_whole_rest_once(monkeypatch, charges, all_back, _half):
    world = World(monkeypatch, charges, policy=False, ended_by="space")
    assert world.cancel() == expected(all_back)
    assert world.cancel() == {}
    assert world.sweep(monkeypatch, "registration_cancelled") == {}
    assert world.sweep(monkeypatch, "registration_cancelled") == {}


@pytest.mark.parametrize(("charges", "all_back", "_half"), CHARGES)
def test_two_sweeps_offer_a_missed_one_once(monkeypatch, charges, all_back, _half):
    world = World(monkeypatch, charges, policy=False, ended_by="space")
    assert world.sweep(monkeypatch, "registration_cancelled") == expected(all_back)
    assert world.sweep(monkeypatch, "registration_cancelled") == {}


@pytest.mark.parametrize(("charges", "_all", "_half"), CHARGES)
def test_without_a_policy_a_person_who_gives_the_place_up_is_offered_nothing(monkeypatch, charges, _all, _half):
    world = World(monkeypatch, charges, policy=False)
    assert world.cancel() == {}
    assert world.sweep(monkeypatch, "registration_cancelled") == {}


@pytest.mark.parametrize(("charges", "_all", "half_back"), CHARGES)
def test_with_a_policy_who_ended_the_place_changes_nothing(monkeypatch, charges, _all, half_back):
    assert World(monkeypatch, charges, percent=50, ended_by="space").cancel() == expected(half_back)


@pytest.mark.parametrize("policy", [True, False])
@pytest.mark.parametrize(("charges", "all_back", "_half"), CHARGES)
def test_a_place_that_ended_with_its_event_is_owed_in_full(monkeypatch, charges, all_back, _half, policy):
    world = World(monkeypatch, charges, percent=50, fee=10, policy=policy, ended_by="event")
    assert world.cancel() == expected(all_back)
    assert world.sweep(monkeypatch, "registration_cancelled") == {}


def test_the_case_says_why_the_whole_amount_is_offered(monkeypatch):
    with monkeypatch.context() as patched:  # each world patches the same functions; a patched one cannot be specced
        single = World(patched, [("100", "0")], policy=False, ended_by="space")
        single.cancel()
    [case] = single.payments[0].refund_cases
    assert (case.status, case.policy_snapshot["rule"], case.policy_snapshot["area"]) == (
        "open", "space_ended_no_policy", "events")
    changed = World(monkeypatch, [("100", "0"), ("200", "0")], policy=False, ended_by="space")
    changed.cancel()
    assert [payment.refund_cases[0].policy_snapshot["shares"][0]["rule"] for payment in changed.payments] == [
        "space_ended_no_policy"] * 2


def test_a_ticket_of_an_order_is_offered_its_share_only_when_the_space_took_it(monkeypatch):
    World(monkeypatch, [("100", "0")], policy=False)  # no policy to ask
    order, payment = NS(event=NS(), makerspace=NS(), currency="usd"), NS()
    ask = lambda ended_by: policy_share(order, D(25), cancelled_at=None, payment=payment, ended_by=ended_by)
    assert ask("space") == (D(25), {"rule": "space_ended_no_policy", "band": "full", "share": "25"})
    assert ask(None) == (D(0), {"rule": "no_policy"})


@pytest.mark.parametrize(("status", "meta", "answer"), [
    ("rejected", {"ended_by": "space"}, "space"),
    ("rejected", {"old_status": "pending_approval"}, None),  # rejected before 1.0.0
    ("rejected", None, None),
    ("cancelled", {"ended_by": "space"}, "space"),
    ("cancelled", {"ended_by": "event"}, "event"),
    ("cancelled", {"old_status": "registered"}, None),  # the person, the system, or an old entry
    ("cancelled", {"reason_code": "event_cancelled"}, None),  # a participant can send any reason code
    ("cancelled", None, None),
    ("registered", {"ended_by": "space"}, None),  # accepted again since
])
def test_who_ended_a_place_is_read_from_the_latest_entry(monkeypatch, status, meta, answer):
    asked = {}

    class Rows:
        def order_by(self, *names):
            assert names == ("-created_at", "-pk")
            return self

        def values_list(self, *_args, **_kwargs):
            return self

        def first(self):
            return meta

    monkeypatch.setattr(AuditLog, "objects", NS(filter=lambda **wanted: asked.update(wanted) or Rows()))
    assert who_ended(NS(pk=5, status=status, event=NS(makerspace_id=7))) == answer
    if status != "registered":
        assert (asked["makerspace_id"], asked["target_id"], asked["action"]) == (7, "5", f"event.registration_{status}")

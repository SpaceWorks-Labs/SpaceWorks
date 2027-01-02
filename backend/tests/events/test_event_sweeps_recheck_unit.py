"""The second attempts of events ask again under the locks, and leave work from another server alone. No database."""
from datetime import timedelta
from types import SimpleNamespace as Row

import pytest
from django.utils import timezone

from apps.events import charge_sweep, guest_pass_reconcile
from apps.events.hackathons import team_payments
from apps.events import programme_charges
from apps.tenant_migration import space_history

NOW = timezone.now()


def test_a_deposit_is_closed_only_while_its_place_is_ended(monkeypatch):
    asked = {}
    monkeypatch.setattr(programme_charges, "close_charge", lambda **values: asked.update(values))
    charge_sweep._close(Row(), "event_deposit", 5, 9, "registration_cancelled", lambda: False)()
    assert asked["payment_id"] == 5 and asked["may_close"]() is False


@pytest.mark.parametrize(("owes", "charge", "raised"), [(True, None, 1), (False, None, 0), (True, object(), 0)])
def test_a_team_charge_is_raised_only_while_it_is_owed(monkeypatch, owes, charge, raised):
    calls, team = [], Row(pk=3)
    event = Row(pk=8, makerspace_id=7)
    monkeypatch.setattr(charge_sweep, "lock_makerspace", lambda *a, **k: calls.append("space"))
    monkeypatch.setattr(charge_sweep, "Event", Row(objects=Row(select_related=lambda *_a: Row(get=lambda **_k: event))))
    monkeypatch.setattr(team_payments, "missing_charges", lambda _event: calls.append("asked") or [team] * owes)
    monkeypatch.setattr(programme_charges, "find_charge", lambda *_a, **_more: charge)
    monkeypatch.setattr(team_payments, "raise_team_charge", lambda _team, *_rest: calls.append("raised"))
    charge_sweep._raise_owed.__wrapped__(event, 3)
    assert calls == ["space", "asked"] + ["raised"] * raised


def test_the_charge_steps_start_when_the_space_came_here(monkeypatch):
    seen, came = [], NOW - timedelta(days=1)
    monkeypatch.setattr(space_history, "here_since", lambda _space: came)
    for name in ("_cancelled_places", "_approved_returns", "_left_teams", "_unraised_teams"):
        monkeypatch.setattr(charge_sweep, name, lambda _space, **values: seen.append(values) or ())
    assert list(charge_sweep.missed_steps(Row(), since=NOW - timedelta(days=7))) == []
    assert [values["since"] for values in seen] == [came] * 4
    # A team keeps no time of leaving: its old charges stay out also when the move is older than the look-back.
    assert seen[2]["here"] == came


def test_the_pass_steps_start_when_the_space_came_here(monkeypatch):
    from apps.makerspaces import platform

    seen, came = {}, NOW - timedelta(days=1)
    monkeypatch.setattr(platform, "feature_enabled", lambda *_a: True)
    monkeypatch.setattr(space_history, "here_since", lambda _space: came)
    monkeypatch.setattr(guest_pass_reconcile, "_correct_live", lambda _space, here: seen.update(here=here) or 0)
    monkeypatch.setattr(guest_pass_reconcile, "_issue_missing", lambda _space, **values: seen.update(values) or 0)
    guest_pass_reconcile.reconcile_space(Row(), now=NOW)
    assert seen["here"] == seen["since"] == came


def test_a_charge_of_a_cancelled_event_is_closed_only_while_the_event_is_cancelled(monkeypatch):
    from apps.events import refund_sweep

    asked = {}
    payment = Row(status="pending")
    rows = Row(select_related=lambda *_a: Row(order_by=lambda *_a: [Row(pk=8)]))
    monkeypatch.setattr(charge_sweep, "missed_steps", lambda *_a, **_k: ())
    monkeypatch.setattr(refund_sweep, "cancelled_events", lambda *_a, **_k: rows)
    monkeypatch.setattr(programme_charges, "cancelled_event_charges", lambda _event: [(5, "event_deposit", 9)])
    monkeypatch.setattr(refund_sweep.Payment, "objects", Row(filter=lambda **_k: Row(
        prefetch_related=lambda *_a: Row(in_bulk=lambda: {5: payment}))))
    monkeypatch.setattr(refund_sweep.Event, "objects", Row(filter=lambda **found: Row(exists=lambda: found)))
    monkeypatch.setattr(programme_charges, "close_charge", lambda **values: asked.update(values))
    [(_subject, work)] = refund_sweep.programme_steps(Row(), since=NOW)
    work()
    assert asked["may_close"]() == {"pk": 8, "status": "cancelled"}


def test_an_old_cancellation_does_not_look_new_in_a_moved_space(monkeypatch):
    from apps.events import refund_sweep

    came, asked = NOW - timedelta(days=1), {}
    found = Row(filter=lambda **values: values)
    monkeypatch.setattr(refund_sweep.Event, "objects", Row(filter=lambda **_k: found))
    monkeypatch.setattr(refund_sweep.AuditLog, "objects", Row(
        filter=lambda **values: asked.update(values) or Row(values_list=lambda *_a, **_k: ["4"])))
    monkeypatch.setattr(refund_sweep, "here_since", lambda _space: None)
    assert refund_sweep.cancelled_events(Row(), since=NOW - timedelta(days=7)) is found and not asked
    monkeypatch.setattr(refund_sweep, "here_since", lambda _space: came)
    assert refund_sweep.cancelled_events(Row(), since=NOW - timedelta(days=7)) == {"pk__in": [4]}
    assert (asked["action"], asked["created_at__gte"]) == ("event.cancelled", came)


@pytest.mark.parametrize("still", [True, False])
def test_a_missing_pass_is_asked_for_again_under_the_space_lock(monkeypatch, still):
    calls = []
    monkeypatch.setattr(guest_pass_reconcile, "lock_makerspaces", lambda *_a, **_k: calls.append("space"))
    monkeypatch.setattr(guest_pass_reconcile, "ensure_event_pass", lambda pk: calls.append(pk) or object())
    rows = Row(filter=lambda **_k: Row(exists=lambda: calls.append("asked") or still))
    assert guest_pass_reconcile._issue.__wrapped__(rows, Row(pk=1), 6) is still
    assert calls == ["space", "asked"] + [6] * still


def test_registrations_that_never_get_a_pass_do_not_hold_back_the_others(monkeypatch):
    """Every run goes on where the last one stopped, however far apart the runs are (R31 R1)."""
    from django.core.cache import cache
    from apps.makerspaces.models import GuestPass
    from tests.operations.test_sweep_rotation import Rows

    class Registrations(Rows):
        def values_list(self, *fields, flat=False):
            return self.values if flat else [(pk, 9) for pk in self.values]

    cache.clear()
    asked = []
    monkeypatch.setattr(guest_pass_reconcile, "_without_pass", lambda *_a, **_k: Registrations(range(1, 7)))
    monkeypatch.setattr(GuestPass, "objects", Row(filter=lambda **_k: Row(values_list=lambda *_a, **_kw: [])))
    monkeypatch.setattr(guest_pass_reconcile, "_issue", lambda _rows, _space, pk: asked.append(pk) or False)
    for _run in range(3):  # all in the same clock hour
        assert guest_pass_reconcile._issue_missing(Row(pk=1), now=NOW, since=NOW, limit=2) == 0
    assert asked == [1, 2, 3, 4, 5, 6]
    cache.clear()

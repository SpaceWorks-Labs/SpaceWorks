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
    monkeypatch.setattr(programme_charges, "find_charge", lambda *_a: charge)
    monkeypatch.setattr(team_payments, "raise_team_charge", lambda _team: calls.append("raised"))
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

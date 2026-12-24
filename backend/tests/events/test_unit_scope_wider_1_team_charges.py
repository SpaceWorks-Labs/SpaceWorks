"""unit-scope-wider-1 F3: team charges of other units are neither listed for, nor raised by, staff of one unit."""
from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import NotFound

from apps.events import unit_scope
from apps.events.judging import people_names, team_charges

EVENT = SimpleNamespace(pk=4, makerspace_id=9, makerspace=SimpleNamespace(pk=9))
ACTOR = SimpleNamespace(pk=1)


def test_missing_team_charges_name_only_teams_whose_leader_is_in_the_unit(monkeypatch):
    from apps.events.hackathons import team_payments
    from apps.events.judging import api_common, options
    teams = [SimpleNamespace(pk=1, name="Near", leader_id=20), SimpleNamespace(pk=2, name="Far", leader_id=30)]
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda actor, space: {20})
    owed = SimpleNamespace(amount=Decimal("5"), currency="inr")
    monkeypatch.setattr(api_common, "admin_event_for", lambda actor, pk: EVENT)
    monkeypatch.setattr(team_charges, "_require", lambda event: None)
    monkeypatch.setattr(team_payments, "team_fee", lambda event: Decimal("5"))
    monkeypatch.setattr(team_payments, "missing_charges", lambda event: teams)
    monkeypatch.setattr(team_payments, "charges_to_close", lambda event: [(team, owed) for team in teams])
    monkeypatch.setattr(options, "currency", lambda space: "inr")
    monkeypatch.setattr(people_names, "with_people", lambda rows, **_: list(rows))
    assert [(row["team_name"], row["required_action"]) for row in team_charges.missing(4, actor=ACTOR)] == [
        ("Near", "raise"), ("Near", "close")]


def test_a_charge_of_another_units_team_is_refused_before_a_replay(monkeypatch):
    from apps.events.models import HackathonTeam

    def refuse(actor, space, user_id):
        assert (space, user_id) == (9, 30)
        raise NotFound()

    leaders = SimpleNamespace(values_list=lambda *a, **k: SimpleNamespace(first=lambda: 30))
    monkeypatch.setattr(HackathonTeam, "objects", SimpleNamespace(filter=lambda **k: leaders))
    monkeypatch.setattr(team_charges, "_require", lambda event: None)
    monkeypatch.setattr(team_charges, "validated", lambda *a: {"action": "raise"})
    monkeypatch.setattr(team_charges, "mutation", lambda *a, **k: nullcontext((EVENT, None)))
    monkeypatch.setattr(team_charges, "command", lambda *a, **k: pytest.fail("the command ran"))
    monkeypatch.setattr(unit_scope, "require", refuse)
    with pytest.raises(NotFound):
        team_charges.raise_now(4, 2, actor=ACTOR, data={})

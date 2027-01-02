"""B01 r4 F3 (decision 2315): the audience gate never stops someone giving up their own entry (no database)."""
import inspect
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.events.hackathons import admission_transactions as transactions, api_context


def _refusing_gate(monkeypatch):
    def refuse(event, actor):
        raise ValidationError({"registration_audience": ["Enable this event audience feature first."]})

    monkeypatch.setattr(transactions, "require_registration_access", refuse)
    monkeypatch.setattr(transactions, "ports", lambda: SimpleNamespace(context_gate=lambda **kw: None))
    monkeypatch.setattr(transactions, "get_object_or_404", lambda *a, **kw: SimpleNamespace())


@pytest.mark.parametrize(("action", "data"), [("application.withdraw", {}), ("application.rsvp", {"decision": "decline"})])
def test_leaving_passes_the_audience_gate(monkeypatch, action, data):
    _refusing_gate(monkeypatch)
    transactions.owner_standing(None, None, action, data)


@pytest.mark.parametrize("decision", ["accept", "waitlist"])
def test_staying_keeps_the_audience_gate(monkeypatch, decision):
    _refusing_gate(monkeypatch)
    with pytest.raises(ValidationError):
        transactions.owner_standing(None, None, "application.rsvp", {"decision": decision})


def test_the_command_boundary_asks_the_same_question():
    assert "if not leaving(action, data):\n                require_registration_access" in inspect.getsource(
        transactions.command.__wrapped__)


def test_the_own_entry_read_passes_only_when_there_is_one(monkeypatch):
    _refusing_gate(monkeypatch)
    has = [True]
    monkeypatch.setattr(transactions, "require_member", lambda actor: None)
    monkeypatch.setattr(transactions, "require_programme", lambda event: "config")
    monkeypatch.setattr(transactions, "HackathonApplication", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **kw: SimpleNamespace(exists=lambda: has[0]))))
    assert transactions.member_event(None, 1, 2, own_entry=True)[1] == "config"
    has[0] = False
    with pytest.raises(ValidationError):
        transactions.member_event(None, 1, 2, own_entry=True)


def test_a_refused_person_keeps_the_routes_to_read_and_leave():
    event = SimpleNamespace(makerspace_id=2, pk=1, public_token="t")
    routes = api_context.routes_for(event, hackathon=True, eligible=False, own_entry=True)
    assert routes["application"] and routes["application_withdraw"] and routes["application_rsvp"]
    assert routes["application_submit"] is None and routes["application_date_review"] is None

"""persona-fx-borrowers F3 without a database: in guest-pass mode a walk-in gets a pass, so closed joining never
disables "Add walk-in" (the service skips ensure_join_allowed there; the GET now says the same)."""

from types import SimpleNamespace

import pytest

from apps.admin_api import views_walk_in
from apps.makerspaces import walk_in_services

CLOSED = {"join_mode": "closed", "application_schema": {"q": 1}, "default_plan": {"join_mode": "closed"},
          "payment_timing": "before_activation", "joining_fee": 5}


@pytest.fixture
def get(monkeypatch):
    space = SimpleNamespace(id=1, pk=1)
    monkeypatch.setattr(views_walk_in, "_makerspace_for_action", lambda *a: space)
    monkeypatch.setattr(views_walk_in, "_require", lambda *a: None)
    monkeypatch.setattr(views_walk_in, "public_admission_payload", lambda _space: dict(CLOSED))
    monkeypatch.setattr(views_walk_in, "module_enabled", lambda _space, _key: True)
    monkeypatch.setattr(views_walk_in, "settings_for", lambda _space: SimpleNamespace(configured=True))
    monkeypatch.setattr(views_walk_in, "PublicAdmissionSerializer", lambda payload: SimpleNamespace(data=payload))

    def call(guest_pass):
        monkeypatch.setattr(walk_in_services, "walk_in_creates_guest_pass", lambda _space: guest_pass)
        return views_walk_in.WalkInMemberCreateView().get(SimpleNamespace(user=object()), 1).data
    return call


def test_guest_pass_mode_with_joining_closed_still_lets_the_desk_add_a_walk_in(get):
    assert get(True)["join_mode"] == "open" and get(True)["default_plan"] is None
    assert get(True)["joining_fee"] == 0


def test_membership_mode_with_joining_closed_still_says_closed(get):
    assert get(False)["join_mode"] == "closed" and get(False)["joining_fee"] == 5

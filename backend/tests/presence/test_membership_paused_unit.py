"""persona-fx-borrowers F10 (decision 2124) without a database: a pause refuses everything but giving back."""
from types import SimpleNamespace

import pytest

from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.machines import sessions_rules
from apps.makerspaces import membership_freeze, request_access
from apps.presence import guard, guest_guard, policy


class Row:
    def __init__(self, row):
        self.row = row

    def __getattr__(self, _name):
        return lambda *_a, **_k: self

    def first(self):
        return self.row


@pytest.fixture
def paused(monkeypatch):
    membership = SimpleNamespace(pk=4, status="active")
    monkeypatch.setattr(guard, "_require_active_identity", lambda *_a, **_k: None)
    monkeypatch.setattr(guard, "claim_context", lambda _user: None)
    monkeypatch.setattr(guard.MakerspaceMembership, "objects", Row(membership))
    monkeypatch.setattr(guard.MakerspaceWaiver, "objects", Row(None))
    state = {"on": True}
    monkeypatch.setattr(membership_freeze, "is_frozen", lambda _membership: state["on"])
    return state


def test_a_paused_membership_is_refused_until_it_is_resumed(paused):
    with pytest.raises(guard.MembershipPaused):
        guard.require_active_member("ada", "space")
    paused["on"] = False
    assert guard.require_active_member("ada", "space").membership.pk == 4


@pytest.mark.parametrize("option", ["return_only", "paused_ok"])
def test_giving_back_and_reading_stay_open(paused, option):
    assert guard.require_active_member("ada", "space", **{option: True}).membership.pk == 4


def test_a_guest_pass_is_no_way_around_the_pause(paused, monkeypatch):
    monkeypatch.setattr(guest_guard, "active_pass_for", lambda *_: SimpleNamespace(pk=1), raising=False)
    with pytest.raises(guard.MembershipPaused):
        guest_guard.require_member_or_guest("ada", "space", presence=False)


def test_check_in_borrowing_and_machine_start_name_the_pause(paused, monkeypatch):
    membership = SimpleNamespace(pk=4)
    with pytest.raises(policy.PresenceError) as check_in:
        policy.require_not_paused(membership)
    assert (check_in.value.status_code, check_in.value.detail["code"]) == (403, "membership_paused")
    with pytest.raises(guard.MembershipPaused):
        request_access.require_current_term(SimpleNamespace(), membership)

    def refuse(*_args):
        raise guard.MembershipPaused()
    monkeypatch.setattr("apps.makerspaces.minors_guard.require_minor_clearance", lambda *_a, **_k: None)
    monkeypatch.setattr(guest_guard, "require_member_or_guest", refuse)
    with pytest.raises(sessions_rules.SessionRefused) as start:
        sessions_rules._person(SimpleNamespace(makerspace="space"), SimpleNamespace(access_status="active", is_active=True))
    assert start.value.code == "membership_paused"


def test_the_answer_is_403_membership_paused():
    answer = workflow_exception_handler(guard.MembershipPaused(), {})
    assert answer.status_code == 403 and answer.data["code"] == "membership_paused"

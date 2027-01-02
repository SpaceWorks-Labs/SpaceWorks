"""Whoever takes a reviewed loan is checked in, as for a desk handout (decision 2132; lead of persona-fx-borrowers F9).

Submission stopped asking for a check-in, and the issue never asked for one, so nothing did.
"""
from types import SimpleNamespace

import pytest

from apps.accounts.models import User
from apps.hardware_requests import guest_lending, handover_workflow, issue_blocks
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.workflow_errors import InvalidTransition
from apps.presence.guard import PresenceRequired


@pytest.fixture
def desk(monkeypatch):
    state = {"modules": {"membership", "presence"}, "shipped": True, "session": None}
    monkeypatch.setattr(guest_lending, "module_enabled", lambda _space, key: key in state["modules"])
    monkeypatch.setattr(guest_lending, "runtime_active", lambda _app: state["shipped"])
    monkeypatch.setattr(guest_lending, "open_session", lambda _user, _space: state["session"])
    return state, SimpleNamespace(makerspace=SimpleNamespace(anonymous_requester_id=99), requester=User(pk=7))


def test_a_borrower_who_is_not_checked_in_is_refused(desk):
    state, request = desk
    with pytest.raises(PresenceRequired):
        guest_lending.require_checked_in(request)
    state["session"] = object()
    guest_lending.require_checked_in(request)


@pytest.mark.parametrize("change", [
    {"modules": {"membership"}}, {"modules": {"presence"}}, {"shipped": False}])
def test_a_space_without_check_in_is_not_stopped(desk, change):
    state, request = desk
    state.update(change)
    guest_lending.require_checked_in(request)


@pytest.mark.parametrize("requester", [None, User(pk=99), User(pk=7, account_kind="staff")])
def test_a_contact_borrower_has_no_account_to_check_in(desk, requester):
    request = desk[1]
    request.requester = requester
    guest_lending.require_checked_in(request)


def test_the_issue_asks_before_the_photo_is_used_and_again_under_the_lock():
    assert issue_blocks.NOT_CHECKED_IN in issue_blocks.BEFORE_EVIDENCE
    assert issue_blocks.NOT_CHECKED_IN in issue_blocks.WITH_LOCKS


@pytest.mark.parametrize("status", [s for s in HardwareRequest.Status.values if s != "accepted"])
def test_a_request_that_is_not_accepted_says_so_before_anything_is_asked_of_the_borrower(status, monkeypatch):
    """The borrower of a returned loan has left; a second click must name the state, not a missing check-in."""
    def asked(*_args, **_kwargs):
        raise PresenceRequired()

    monkeypatch.setattr(handover_workflow, "require_issue_gates", asked)
    with pytest.raises(InvalidTransition) as refused:
        handover_workflow.issue_request(object(), HardwareRequest(status=status, makerspace_id=1), 4)
    assert refused.value.replay_code == "request_state_changed"

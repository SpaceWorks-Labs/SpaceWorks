"""Flow audit 1.0.0 (lane FLOW-EVENTS): raising a volunteer shift's capacity fills the waitlist (FIFO)."""
from uuid import uuid4

import pytest

from apps.events.contributions import management_workflow, shift_workflow
from apps.events.contributions.models import EventShiftSignup
from tests.events.programme.contributions.helpers import setup_shift

pytestmark = pytest.mark.django_db


def _fill(settings):
    _, event, _, shift, users, roles, adapter = setup_shift(settings)
    for user, role in zip(users, roles):
        shift_workflow.apply(actor=user, event_id=event.pk, shift_id=shift.pk,
                             payload={"operation_id": uuid4(), "expected_version": shift.version,
                                      "role_assignment_id": role.pk})
        shift.refresh_from_db()
    states = {s.member_id: s.state for s in EventShiftSignup.objects.filter(shift=shift)}
    assert states == {users[0].pk: "approved", users[1].pk: "waitlisted"}
    return event, shift, users, adapter.issuer


def _edit(event, shift, issuer, **changes):
    shift.refresh_from_db()
    return management_workflow.save_shift(actor=issuer, event_id=event.pk, shift_id=shift.pk,
                                          payload={"operation_id": uuid4(), "expected_version": shift.version, **changes})


def _state(shift, user):
    return EventShiftSignup.objects.get(shift=shift, member=user).state


def test_raising_capacity_promotes_the_waitlisted_signup(settings):
    event, shift, users, issuer = _fill(settings)
    _edit(event, shift, issuer, capacity=2)
    assert _state(shift, users[1]) == "approved"


def test_unlimited_capacity_promotes_and_an_unrelated_edit_does_not(settings):
    event, shift, users, issuer = _fill(settings)
    _edit(event, shift, issuer, task="Workshop setup, early")
    assert _state(shift, users[1]) == "waitlisted"  # still full: nothing to promote into
    _edit(event, shift, issuer, capacity=0)
    assert _state(shift, users[1]) == "approved"


def test_stub_promotion_leaves_the_waitlist_stranded(settings, monkeypatch):
    # Stubbed-fix proof: without the promotion call the capacity edit succeeds but the waitlist stays stranded.
    event, shift, users, issuer = _fill(settings)
    monkeypatch.setattr(shift_workflow, "promote_locked", lambda **kwargs: None)
    _edit(event, shift, issuer, capacity=2)
    assert _state(shift, users[1]) == "waitlisted"

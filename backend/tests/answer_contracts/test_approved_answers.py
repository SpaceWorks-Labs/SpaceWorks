"""What staff approve is what they read (api-contract-r3 F1)."""
from types import SimpleNamespace

import pytest

from apps.admin_api.bulk_decision_inputs import RegistrationBulkIds
from apps.admin_api.bulk_decisions import RegistrationBulkDecideView
from apps.events.programme.commands import ProgrammeConflict
from apps.events.serializers_staff_tools import RegistrationApproveSerializer
from apps.events.services_registration_fences import require_seen_version
from apps.events.views_admin_registrations import EventRegistrationApproveView


def test_an_approval_names_the_answers_that_were_read():
    row = SimpleNamespace(version=4)
    require_seen_version(row, 4)
    require_seen_version(row, None)  # a client that does not send it keeps working
    with pytest.raises(ProgrammeConflict) as refused:
        require_seen_version(row, 3)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "stale_version" and refused.value.detail["current_version"] == 4


def test_the_approve_route_and_the_batch_take_the_version(monkeypatch):
    read = EventRegistrationApproveView().read_input(SimpleNamespace(data={"expected_version": 3}))
    assert read == {"expected_version": 3}
    assert not RegistrationApproveSerializer(data={"version": 3}).is_valid()
    body = {"ids": [31, 32], "versions": {"31": 3}}
    assert RegistrationBulkIds(data=body).is_valid()
    from apps.events import services_registration_state as state
    seen = []
    monkeypatch.setattr(state, "approve_registration", lambda row, *, actor, expected_version: seen.append((row, expected_version)))
    view = RegistrationBulkDecideView()
    monkeypatch.setattr(view, "row", lambda actor, pk, decision: pk)
    view._payload(SimpleNamespace(data=body), "approve")
    for pk in (31, 32):
        view.decide(None, pk, "approve", "")
    assert seen == [(31, 3), (32, None)]


def test_the_service_itself_refuses_an_approval_of_changed_answers(monkeypatch):
    """The real `approve_registration`, stopped where its first database question would come."""
    from apps.events import organization_audience
    from apps.events import services_registration_state as state
    event = SimpleNamespace(pk=4, registration_requires_approval=True)
    row = SimpleNamespace(pk=31, event_id=4, version=4, status="pending_approval")
    monkeypatch.setattr(state, "_boundary", lambda: SimpleNamespace(_locked_event=lambda pk, lock_makerspace: event))
    monkeypatch.setattr(state, "_lock_registration", lambda event, pk: row)
    for name in ("_fence", "require_ordinary_transition"):
        monkeypatch.setattr(state, name, lambda *a: None)
    monkeypatch.setattr(state, "_decision_is_open", lambda event: True)

    def went_on(*args):
        raise LookupError("the approval went on")
    monkeypatch.setattr(organization_audience, "require_queued_admission", went_on)
    approve = state.approve_registration
    while hasattr(approve, "__wrapped__"):
        approve = approve.__wrapped__
    with pytest.raises(ProgrammeConflict) as refused:
        approve(row, actor=None, expected_version=3)
    assert refused.value.detail["code"] == "stale_version" and row.status == "pending_approval"
    for seen in (4, None):
        with pytest.raises(LookupError):
            approve(row, actor=None, expected_version=seen)

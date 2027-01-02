"""REVIEWFIX-630-B F1/F2/F4: gone events, transient refusals and the digest sweep (583, 605, 613)."""
from contextlib import contextmanager

import pytest
from rest_framework.exceptions import APIException, NotFound

from apps.audit.models import AuditLog
from apps.encryption.events_admission import strict_scope
from apps.events import approval_digest, services_write_boundary
from apps.events.models import Event
from apps.events.notice_admission import run_admitted
from apps.events.orders_attendees import prepare_invite
from apps.integrations.models_contract import NotificationEnvelope
from tests.events.invitation_recovery_support_r26 import held_invitation
from tests.l2_local.helpers import on
from tests.l2_local.test_approval_digest import pending_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events,
              pytest.mark.usefixtures("events_rail")]  # the pending order must hold its seat (decision 2144)


def _gone_event():
    return Event(pk=2_000_000_000)


def test_run_admitted_skips_an_event_that_no_longer_exists_without_calling_the_notice():
    called = []
    with strict_scope(fresh=True):
        assert run_admitted(_gone_event(), lambda: called.append(True)) is None
    assert called == []


def test_run_admitted_outside_strict_scope_just_runs_the_function():
    # run_admitted is registered as a fresh strict ENTRY (services_capabilities.COMMAND_CAPABILITIES), so the
    # registered callable always opens its own strict scope: it can never be "outside" one. The premise belongs to
    # the plain function behind the wrapper (a caller that is not an events entry), so call that one with the fence off.
    from inspect import unwrap
    from apps.encryption import events_admission
    token = events_admission._strict.set(False)
    try:
        assert unwrap(run_admitted)(_gone_event(), lambda: "ran") == "ran"
    finally:
        events_admission._strict.reset(token)


def test_run_admitted_registered_entry_always_opens_its_own_strict_scope():
    # The other half of the 630b premise: the REGISTERED callable is a fresh strict entry, so even with the
    # fence pinned off by the caller it still runs strict (and still skips a gone event without the notice).
    from apps.encryption import events_admission
    assert events_admission.is_strict_entry(run_admitted)
    called = []
    token = events_admission._strict.set(False)
    try:
        assert run_admitted(_gone_event(), lambda: called.append(True)) is None
    finally:
        events_admission._strict.reset(token)
    assert called == []


def _refusing(exc):
    @contextmanager
    def refuse(*args, **kwargs):
        raise exc
        yield
    return refuse


def test_prepare_invite_propagates_a_transient_503_so_the_outbox_retries(monkeypatch):
    world = held_invitation("tickets")
    transient = APIException("Event pii unavailable.")
    transient.status_code = 503
    monkeypatch.setattr(services_write_boundary, "read_boundary", _refusing(transient))
    with pytest.raises(APIException) as caught:
        prepare_invite(world.log)
    assert caught.value.status_code == 503


@pytest.mark.parametrize("exc", [NotFound(), Event.DoesNotExist()])
def test_prepare_invite_ends_the_mail_on_a_definite_refusal(monkeypatch, exc):
    world = held_invitation("tickets")
    monkeypatch.setattr(services_write_boundary, "read_boundary", _refusing(exc))
    assert prepare_invite(world.log) is False


def test_digest_counts_only_created_digests_and_audits_truthfully(monkeypatch):
    space, staff, event = pending_space()
    on(space, "events.approval_digest")
    audits = AuditLog.objects.filter(makerspace=space, action="event.approval_digest_sent")
    # A refused admission answers None: the sweep still reports the eligible recipient, but nothing was created.
    monkeypatch.setattr("apps.events.notice_admission.run_admitted", lambda event, function: None)
    assert approval_digest.send_for_space(space) == 1
    assert not NotificationEnvelope.objects.filter(source_kind=approval_digest.SOURCE).exists()
    assert not audits.exists()
    monkeypatch.undo()
    assert approval_digest.send_for_space(space) == 1
    assert audits.get().meta["recipients"] == 1

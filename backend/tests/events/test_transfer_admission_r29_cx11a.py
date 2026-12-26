"""R8-3/520 transfer standing survives the command's repeated live admission."""
from contextlib import contextmanager
from uuid import uuid4

import pytest
from django.test import override_settings
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.core.lock_order import makerspace_write_boundary
from apps.encryption.crypto import is_envelope
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events import services_write_boundary as boundary
from apps.events.models import EventTicketTransfer
from apps.events.orders_attendees import token_digest
from tests.events.orders_helpers import settings_for
from tests.events.preparation_helpers_r18_cx11a import cold_event_world, block_all_preparation
from tests.events.test_preparation_refusals_r16_cx11a import retained, remove_only
from tests.events.test_submission_preparation_order_r15_cx11a import no_custody
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "member_accounts"])
def test_recipient_prerequisite_changed_at_command_entry_precedes_transfer_gate_and_preparation(
        cold_event_world, monkeypatch, native, key):
    space, event, _, registration, recipient, _, clients = cold_event_world
    settings_for(event, transfers_allowed=True)
    token = uuid4().hex
    cold = MakerspaceEncryptionKey.objects.filter(makerspace=space).exists()
    with override_settings(PII_ENCRYPTION_ENABLED=cold):
        transfer = EventTicketTransfer.objects.create(makerspace=space, registration=registration,
            from_member=registration.member, to_email=recipient.email, token_digest=token_digest(token),
            expires_at=event.starts_at)
    stored = EventTicketTransfer.objects.filter(pk=transfer.pk).values_list("to_email", flat=True).get()
    assert is_envelope(stored) == cold
    assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == int(cold)
    original_token, version = registration.checkin_token, registration.version
    original = boundary.write_boundary
    saved, snapshots, unchanged, calls = [], [], [], []

    def invoke():
        return clients[native].post(reverse("member-ticket-transfer-accept", kwargs={"token": token}))

    @contextmanager
    def switched(target, **kwargs):
        # The switch changes while the command is already running, so it is admitted like any other write.
        with makerspace_write_boundary((space.pk,), role="write", pii_tenants=()):
            saved.append(remove_only(space, key))
        snapshots.append(retained(space))
        with monkeypatch.context() as blocked:
            calls.append(block_all_preparation(blocked))
            # Authentication already ran; catch every later SQL write directly.
            with no_writes():
                try:
                    with original(target, **kwargs):
                        yield
                finally:
                    unchanged.append(retained(space) == snapshots[-1])

    with monkeypatch.context() as timing:
        timing.setattr(boundary, "write_boundary", switched)
        response = invoke()
    assert response_pair(response) == (403, "membership_required")
    assert len(saved) == 1 and calls == [[]] and unchanged == [True]
    assert retained(space) == snapshots[0]
    no_custody(space)

    space.enabled_modules = saved[0]
    space.save(update_fields=["enabled_modules"])
    assert response_pair(invoke()) == (201, None)
    registration.refresh_from_db()
    transfer.refresh_from_db()
    assert (registration.member_id, registration.email, registration.status, registration.version) == (
        recipient.pk, recipient.email, "registered", version + 1)
    assert registration.checkin_token != original_token
    assert (transfer.status, transfer.accepted_by_id) == ("accepted", recipient.pk)
    assert transfer.decided_at is not None
    assert AuditLog.objects.filter(makerspace=space, action="event.ticket_transferred",
                                   target_id=str(registration.pk)).count() == 1


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "member_accounts", "events.transfers", "events"])
def test_unknown_transfer_bearer_keeps_its_exact_refusal_in_every_switch_state(
        cold_event_world, monkeypatch, native, key):
    space, _, _, _, _, _, clients = cold_event_world
    from tests.modules.test_switch_matrix_objects_ev_support import disable
    field, original = disable(space, key)
    for enabled in (False, True):
        if enabled:
            with makerspace_write_boundary((space.pk,), role="write", pii_tenants=()):
                setattr(space, field, original)
                space.save(update_fields=[field])
        before = retained(space)
        with monkeypatch.context() as blocked:
            calls = block_all_preparation(blocked)
            with no_writes(http=True):
                response = clients[native].post(reverse("member-ticket-transfer-accept",
                    kwargs={"token": "unknown-transfer-bearer"}))
            assert response_pair(response) == (404, "claim_invalid")
            assert calls == []
            assert retained(space) == before
            no_custody(space)


@pytest.mark.parametrize("key", ["membership", "member_accounts"])
def test_internal_transfer_command_requires_the_validated_bearer_before_prerequisite_disclosure(
        cold_event_world, monkeypatch, key):
    from django.http import Http404
    from apps.events import transfers
    from apps.hardware_requests.exceptions import workflow_exception_handler
    space, event, _, registration, recipient, _, _ = cold_event_world
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        transfer = EventTicketTransfer.objects.create(makerspace=space, registration=registration,
            from_member=registration.member, to_email=recipient.email, token_digest=token_digest(uuid4().hex),
            expires_at=event.starts_at)
    remove_only(space, key)
    before = retained(space)
    calls = block_all_preparation(monkeypatch)
    with no_writes(), pytest.raises(Http404) as caught:
        transfers._accept(registration, member=recipient, actor=recipient,
            transfer_id=transfer.pk, transfer_token_digest="0" * 64)
    assert response_pair(workflow_exception_handler(caught.value, {})) == (404, "not_found")
    assert calls == []
    assert retained(space) == before
    no_custody(space)

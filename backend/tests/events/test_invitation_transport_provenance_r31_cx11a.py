"""A selected platform HTTP connection keeps its provenance across settings races."""
import re
from contextlib import ExitStack

import pytest
from django.core.mail import EmailMultiAlternatives
from django.db import connection
from django.utils import timezone

from apps.events.orders_claims import find_claim
from apps.events.orders_attendees import invite_token
from apps.integrations import email
from apps.integrations.delivery_content import content
from apps.integrations.dispatch import dispatch_email
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.models import EmailLog
from apps.integrations.tasks import _claim_log, deliver_email_task
from apps.operations.models import CloudEmailReservation
from apps.space_controls.write_policy import _permits
from tests.events.invitation_recovery_support_r26 import original_intent
from tests.events.test_invitation_credential_quota_r30_cx11a import (
    invitation, remove_own, set_limit, snapshot, usage,
)
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events,
              pytest.mark.usefixtures("events_rail")]  # the pending order must hold its seat (decision 2144)


def token_from(body):
    return re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", body).group(1)


@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("limit", [0, 1], ids=["zero", "exhausted"])
def test_selected_platform_http_credentials_require_one_slot_even_after_own_credentials_restore(
        kind, limit, settings, monkeypatch):
    world = invitation(kind, settings, monkeypatch, outcome="success")
    claimed = _claim_log(world.log.pk)
    assert claimed is not None and claimed.status == "sending"
    assert (claimed.attempts, claimed.provider_source, claimed.source_metadata["quota_admission"]) == (0, "", "reserved")
    original_token = invite_token(world.seat.pk, claimed.source_metadata["revision"])
    assert find_claim(original_token).pk == world.seat.pk
    own_config = world.space.email_provider_config

    def restore_own():
        world.space.email_provider, world.space.email_provider_config = "resend", own_config
        world.space.save(update_fields=["email_provider", "email_provider_config"])

    set_limit(world, limit)
    if limit:
        remove_own(world)
        filler = dispatch_email(to_email="r31-filler@example.org", subject="Reserved slot", text_body="Other mail",
                                makerspace=world.space, sync=False)
        assert (filler.status, filler.provider_source) == ("pending", "platform")
        restore_own()
    original, selected, snapshots, tokens = email.makerspace_mail_connection, [], [], []
    before = snapshot(world)

    with ExitStack() as guards, monkeypatch.context() as timing:
        def select_then_restore(space, **_more):
            remove_own(world, space, inherit=True)
            transport, sender = original(space, **_more)
            # This is the actual HTTP backend/configuration, not a mocked tuple.
            assert type(transport).__module__ == "apps.integrations.mail_providers.resend"
            assert (transport.spaceworks_mail_config.provider, transport.spaceworks_mail_config.sender,
                    transport.spaceworks_mail_config.credentials["api_key"]) == (
                        "resend", "platform@example.org", "platform-r30-key")
            assert transport.provider_source == "platform" and sender == "platform@example.org"
            selected.append((transport, sender))
            restore_own()
            space.refresh_from_db()
            assert space.get_email_provider_config()["api_key"] == "own-r30-key"
            assert transport.spaceworks_mail_config.credentials["api_key"] == "platform-r30-key"
            tokens.append(token_from(content(claimed).text_body))
            snapshots.append(snapshot(world))
            guards.enter_context(no_writes())
            return transport, sender

        timing.setattr(email, "makerspace_mail_connection", select_then_restore)
        _deliver(claimed)
    assert len(selected) == len(snapshots) == len(tokens) == 1
    assert tokens == [original_token]
    assert snapshots == [before] and snapshot(world) == before
    assert world.calls == [] and world.accepted == []
    assert usage(world) == (1 + limit, 1 + limit, limit)
    assert CloudEmailReservation.objects.filter(log_id=world.log.pk).count() == 0
    world.log.refresh_from_db()
    assert (world.log.status, world.log.error, world.log.provider_source, world.log.attempts) == ("sending", "", "", 0)
    assert find_claim(tokens[0]).pk == world.seat.pk
    original_intent(world, world.intent)

    # Keep the very same selected platform connection, while the database still
    # advertises own credentials. Only the platform allowance changes.
    set_limit(world, limit + 1)
    transport, sender = selected[0]
    original_send = EmailMultiAlternatives.send

    def accepted(message, **kwargs):
        assert connection.get_autocommit() and not connection.in_atomic_block
        assert _permits.get() == frozenset()
        assert message.connection is transport
        assert message.connection.provider_source == "platform"
        assert message.connection.spaceworks_mail_config.credentials["api_key"] == "platform-r30-key"
        assert token_from(message.body) == tokens[0]
        # Reservation is committed before the first provider call.
        current = EmailLog.objects.get(pk=world.log.pk)
        assert (current.status, current.provider_source, current.attempts) == ("sending", "platform", 0)
        assert usage(world) == (1 + limit, 1 + limit, 1 + limit)
        return original_send(message, **kwargs)

    with monkeypatch.context() as recovery:
        recovery.setattr(email, "makerspace_mail_connection", lambda space, **_more: (transport, sender))
        recovery.setattr(EmailMultiAlternatives, "send", accepted)
        _deliver(claimed)
    world.log.refresh_from_db()
    assert (world.log.status, world.log.error, world.log.provider_source, world.log.attempts,
            world.log.provider_name) == ("sent", "", "platform", 1, "resend")
    assert world.log.source_metadata["platform_quota_month"] == timezone.now().date().replace(day=1).isoformat()
    assert usage(world) == (1 + limit, 1 + limit, 1 + limit)
    assert len(world.calls) == len(world.accepted) == 1
    assert world.accepted[0][0] == [world.seat.attendee_email]
    assert token_from(world.accepted[0][1]) == tokens[0]
    assert list(CloudEmailReservation.objects.filter(log_id=world.log.pk).values_list("state", flat=True)) == ["accepted"]
    saved = snapshot(world)
    for _ in range(2):
        deliver_email_task.run(world.log.pk)
        _deliver(world.log)
        assert snapshot(world) == saved and len(world.calls) == len(world.accepted) == 1
        original_intent(world, world.intent)

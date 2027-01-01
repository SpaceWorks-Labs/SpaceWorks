"""A platform quota reservation never overrides a later explicit sender opt-out."""
from contextlib import ExitStack

import pytest
from django.core.mail import EmailMultiAlternatives
from django.db import connection

from apps.events.orders_attendees import invite_token
from apps.events.orders_claims import find_claim
from apps.integrations import email
from apps.integrations.dispatch_delivery import _deliver
from apps.integrations.models import ChannelConfiguration
from apps.integrations.services import readmit_platform_slot
from apps.integrations.tasks import _claim_log, deliver_email_task
from apps.operations.models import CloudEmailReservation
from tests.events.invitation_recovery_support_r26 import original_intent
from tests.events.test_invitation_credential_quota_r30_cx11a import (
    invitation, remove_own, set_limit, snapshot, usage,
)
from tests.events.test_invitation_transport_provenance_r31_cx11a import token_from
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events,
              pytest.mark.usefixtures("events_rail")]  # the pending order must hold its seat (decision 2144)


@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("claim", [False, True], ids=["pending", "sending"])
@pytest.mark.parametrize("restore_own", [False, True], ids=["unchanged-tenant", "own-restored"])
def test_reserved_platform_invitation_readmits_live_optin_without_a_second_slot(
        kind, claim, restore_own, settings, monkeypatch):
    world = invitation(kind, settings, monkeypatch, outcome="success")
    own_config = world.space.email_provider_config
    remove_own(world, inherit=True)
    world.log.refresh_from_db()
    set_limit(world, 1)
    # Reserve via the real policy service while pending, before selecting transport.
    assert readmit_platform_slot(world.log, platform_path=True) is True
    assert (world.log.status, world.log.provider_source) == ("pending", "platform")
    assert usage(world) == (1, 1, 1)
    cfg, _ = ChannelConfiguration.objects.get_or_create(makerspace=world.space, channel="email")
    cfg.use_platform_sender = True
    cfg.save(update_fields=["use_platform_sender"])
    log = _claim_log(world.log.pk) if claim else world.log
    assert log is not None and log.status == ("sending" if claim else "pending")
    token = invite_token(world.seat.pk, log.source_metadata["revision"])
    assert find_claim(token).pk == world.seat.pk
    original, selected, kept = email.makerspace_mail_connection, [], []

    with ExitStack() as guards, monkeypatch.context() as timing:
        def selected_before_optout(space, **_more):
            transport, sender = original(space, **_more)
            assert type(transport).__module__ == "apps.integrations.mail_providers.resend"
            assert (transport.provider_source, sender,
                    transport.spaceworks_mail_config.credentials["api_key"]) == (
                        "platform", "platform@example.org", "platform-r30-key")
            selected.append((transport, sender))
            cfg.use_platform_sender = False
            cfg.save(update_fields=["use_platform_sender"])
            if restore_own:
                world.space.email_provider, world.space.email_provider_config = "resend", own_config
                world.space.save(update_fields=["email_provider", "email_provider_config"])
                space.refresh_from_db()
                assert space.get_email_provider_config()["api_key"] == "own-r30-key"
            kept.append(snapshot(world))
            guards.enter_context(no_writes())
            return transport, sender

        timing.setattr(email, "makerspace_mail_connection", selected_before_optout)
        _deliver(log)
    assert len(selected) == len(kept) == 1
    assert snapshot(world) == kept[0]
    assert world.calls == world.accepted == []
    assert usage(world) == (1, 1, 1)
    assert CloudEmailReservation.objects.filter(log_id=log.pk).count() == 0
    world.log.refresh_from_db()
    assert (world.log.status, world.log.provider_source, world.log.attempts, world.log.error) == (
        "sending" if claim else "pending", "platform", 0, "")
    assert find_claim(token).pk == world.seat.pk
    original_intent(world, world.intent)

    cfg.use_platform_sender = True
    cfg.save(update_fields=["use_platform_sender"])
    transport, sender = selected[0]
    original_send = EmailMultiAlternatives.send

    def accepted(message, **kwargs):
        assert connection.get_autocommit() and not connection.in_atomic_block
        assert message.connection is transport
        assert message.connection.provider_source == "platform"
        assert token_from(message.body) == token
        assert usage(world) == (1, 1, 1)  # The single original reservation still suffices at limit.
        return original_send(message, **kwargs)

    with monkeypatch.context() as recovery:
        recovery.setattr(email, "makerspace_mail_connection", lambda space, **_more: (transport, sender))
        recovery.setattr(EmailMultiAlternatives, "send", accepted)
        _deliver(log)
    world.log.refresh_from_db()
    assert (world.log.status, world.log.provider_source, world.log.provider_name, world.log.attempts) == (
        "sent", "platform", "resend", 1)
    assert usage(world) == (1, 1, 1)
    assert len(world.calls) == len(world.accepted) == 1
    assert world.accepted[0][0] == [world.seat.attendee_email]
    assert token_from(world.accepted[0][1]) == token
    assert list(CloudEmailReservation.objects.filter(log_id=log.pk).values_list("state", flat=True)) == ["accepted"]
    kept = snapshot(world)
    for _ in range(2):
        deliver_email_task.run(log.pk)
        _deliver(world.log)
        assert snapshot(world) == kept
        assert len(world.calls) == len(world.accepted) == 1
        original_intent(world, world.intent)

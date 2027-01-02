import hashlib
from threading import Event
from types import SimpleNamespace

import pytest
from django.db import close_old_connections, connection, connections, transaction

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.integrations.messaging.consent import grant_consent
from apps.integrations.messaging.protections import recipient_hash
from apps.integrations.messaging.stops import _append_stop_consent, suppress_recipient
from apps.integrations.models import MessagingConsent
from apps.integrations.models_endpoints import ChannelConfiguration
from apps.integrations.notification_destination_events import apply_destination_event
from apps.integrations.notification_providers import CallbackEvent
from apps.integrations.notification_sender import configuration_sender_key
from apps.makerspaces.models import Makerspace
from tests.messaging.canonical_helpers import platform_whatsapp, verified_endpoint, whatsapp_channel
from tests.support.concurrency import _BoundedThreadPoolExecutor


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("stop_path", ["destination_event", "consent"])
def test_whatsapp_stop_waits_for_makerspace_before_child_lock(space, member, stop_path):
    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL row locks required")
    platform_whatsapp()
    config = whatsapp_channel(space)
    endpoint = verified_endpoint(member, config)
    sender = configuration_sender_key(config)
    sender_lock = int.from_bytes(hashlib.sha256(f"whatsapp:{sender}".encode()).digest()[:8], "big", signed=True)
    if stop_path == "consent":
        grant_consent(user=member, makerspace_id=space.pk, channel="whatsapp", action="opted_in")
        phone = recipient_hash("phone", member.phone_e164)
        suppress_recipient("whatsapp", sender, phone)
        event = SimpleNamespace(channel="whatsapp", sender_key=sender)
        lock_model, lock_id = User, member.pk

        def apply_stop():
            return _append_stop_consent(event, space.pk, member.pk, phone)
    else:
        event = CallbackEvent(endpoint_id=endpoint.pk, opt_out=True)
        lock_model, lock_id = ChannelConfiguration, config.pk

        def apply_stop():
            return apply_destination_event(config, event)

    first_lock, acquired_space = Event(), Event()
    order = []

    def capture(execute, sql, params, many, context):
        if "pg_advisory_xact_lock" in sql and params and params[0] == sender_lock:
            order.append("sender")
        if 'FROM "makerspaces_makerspace"' in sql and "FOR KEY SHARE" in sql and not acquired_space.is_set():
            order.append("makerspace")
            first_lock.set()
            result = execute(sql, params, many, context)
            acquired_space.set()
            return result
        if f'FROM "{lock_model._meta.db_table}"' in sql and "FOR UPDATE" in sql:
            order.append("child")
            first_lock.set()
        return execute(sql, params, many, context)

    def run_stop():
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            with connection.execute_wrapper(capture):
                return apply_stop()
        finally:
            connections.close_all()

    with _BoundedThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Makerspace.objects.select_for_update().get(pk=space.pk)
            pending = pool.submit(run_stop)
            assert first_lock.wait(10)
            assert order == (["sender", "makerspace"] if stop_path == "consent" else ["makerspace"])
            assert not acquired_space.is_set()
            lock_model.objects.select_for_update(nowait=True).get(pk=lock_id)
        result = pending.result(timeout=10)
    assert acquired_space.is_set()
    assert order[-2:] == ["makerspace", "child"]

    if stop_path == "destination_event":
        assert result is True
        endpoint.refresh_from_db()
        assert (endpoint.verification_state, endpoint.revoked_at is not None) == ("revoked", True)
        audit = AuditLog.objects.get(action="notification.endpoint_revoked", makerspace=space, target_id=str(endpoint.pk))
        assert audit.meta == {"channel": "whatsapp"}
    else:
        consent = MessagingConsent.objects.get(makerspace=space, user=member, source="inbound_stop")
        assert (consent.channel, consent.action) == ("whatsapp", "opted_out")
        audit = AuditLog.objects.get(action="messaging.consent_recorded", makerspace=space, target_id=str(consent.pk))
        assert audit.meta == {"fields": ["channel", "action", "source"]}

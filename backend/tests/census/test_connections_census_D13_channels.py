"""Each room channel with real Events/Bookings producers and personal email fallback."""
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.bookings.models import BookableSpace, Booking
from apps.events.models import Event, EventRegistration
from apps.integrations.models import NotificationDeliveryLog, NotificationPreference as Matrix
from apps.integrations.models_endpoints import ChannelConfiguration, NotificationEndpoint
from apps.integrations.notification_resolution import resolve
from apps.notifications.models_preferences import NotificationPreference
from tests.accounts.account_factories import make_membership
from tests.return_helpers import make_user
from tests.test_channel_provider_failures import _destination
from tests.census.creator_observations_census_D01 import snapshot
from tests.census.switches_census_D13 import flip_module, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_email,
              pytest.mark.area_discord, pytest.mark.area_mattermost, pytest.mark.area_slack]


def source_world(source, channel):
    space = world("d13-channel-source", {"events", "bookings", "email", "notifications", channel})
    user = make_user("d13-channel-owner", access_status="active", email_verified_at=timezone.now())
    make_membership(user, space)
    now = timezone.now()
    if source == "events":
        row = Event.objects.create(makerspace=space, title="D13 event", status="published",
            starts_at=now + timedelta(days=2), ends_at=now + timedelta(days=2, hours=1))
        registration = EventRegistration.objects.create(event=row, member=user, name="D13 owner", email=user.email,
            status="registered", registered_via_makerspace=space)
    else:
        room = BookableSpace.objects.create(makerspace=space, name="D13 booked room", is_public=True)
        row = Booking.objects.create(space=room, member=user, name="D13 owner", email=user.email,
            starts_at=now + timedelta(days=2), ends_at=now + timedelta(days=2, hours=1), status="confirmed")
        registration = None
    for transport in (channel, "email"):
        Matrix.objects.update_or_create(makerspace=space, feature=source, channel=transport, defaults={"enabled": True})
    return space, user, row, registration


def personal_envelope(source, row, registration, user):
    if source == "events":
        from apps.events.notification_envelopes import owner_envelope
        return owner_envelope(row, "registration_created", registration, "d13-intent")
    from apps.bookings.notifications import _emit, requester_content
    from apps.integrations.email_templates_fablab import bookings_context
    rendered = requester_content(row, "confirmed", bookings_context(row, "confirmed"))
    return _emit(row, "confirmed", user.pk, "requester", "bookings.lifecycle", rendered)


@pytest.mark.parametrize("source", ["events", "bookings"])
@pytest.mark.parametrize("channel", ["discord", "mattermost", "slack", "telegram"])
def test_each_real_source_uses_email_fallback_when_its_selected_chat_is_off(source, channel, monkeypatch, settings):
    settings.TELEGRAM_BOT_TOKEN = "123456:d13-fixture-bot-token"
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", Mock())
    space, user, row, registration = source_world(source, channel)
    config = ChannelConfiguration.objects.create(makerspace=space, channel=channel, provider=channel,
        enabled=True, personal_enabled=True, integration_identity="d13-provider")
    endpoint = NotificationEndpoint.objects.create(makerspace=space, user=user, configuration=config,
        channel=channel, provider=channel, destination="d13-private", provider_subject="d13-subject",
        identity_digest="b" * 64, integration_identity=config.integration_identity,
        integration_generation=config.generation, verified_at=timezone.now(), consented_at=timezone.now(), consent_version="v1")
    NotificationPreference.objects.create(makerspace=space, user=user, category=source,
        channels=[channel], email_fallback=True)
    envelope = personal_envelope(source, row, registration, user)
    assert envelope is not None, "the real producer must persist the source-backed owner envelope"
    selected = lambda: {target.channel for target in resolve(envelope)}
    assert selected() == {channel}
    kept = snapshot((type(row).objects.filter(pk=row.pk), type(envelope).objects.filter(pk=envelope.pk)))
    flip_module(space, channel, on=False)
    assert selected() == {"email"}
    endpoint.refresh_from_db()
    assert endpoint.revoked_at is not None
    flip_module(space, channel, on=True)
    # Reinstall cannot resurrect the person's revoked provider consent.
    assert selected() == {"email"}
    flip_module(space, "email", on=False)
    assert selected() == set()
    flip_module(space, "email", on=True)
    assert selected() == {"email"}
    assert snapshot((type(row).objects.filter(pk=row.pk), type(envelope).objects.filter(pk=envelope.pk))) == kept


@pytest.mark.parametrize("source", ["events", "bookings"])
@pytest.mark.parametrize("channel", ["discord", "mattermost", "slack"])
def test_each_real_room_producer_records_the_exact_channel_off_skip_and_restored_send(
        source, channel, monkeypatch, django_capture_on_commit_callbacks):
    from apps.events.notifications import _rooms
    from apps.bookings.notifications import notify_booking_status
    space, _, row, registration = source_world(source, channel)
    ChannelConfiguration.objects.create(makerspace=space, channel=channel, provider=channel,
        enabled=True, room_enabled=True)
    destination = _destination(space, channel)
    credentials = snapshot((type(destination).objects.filter(pk=destination.pk),))
    transport = Mock(return_value=True)
    monkeypatch.setattr("apps.integrations.webhooks.send_webhook", transport)
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", Mock())
    logs = NotificationDeliveryLog.objects.filter(makerspace=space, channel=channel, feature=source)

    def produce():
        row.refresh_from_db()
        with django_capture_on_commit_callbacks(execute=True):
            if source == "events":
                _rooms(row.pk, space, "published", None, sync=True)
            else:
                notify_booking_status.__wrapped__(row, "confirmed", sync=True)

    produce()
    first = logs.get()
    assert (first.status, first.error, first.attempts, first.destination_id) == ("sent", "", 1, destination.pk)
    assert transport.call_count == 1
    flip_module(space, channel, on=False)
    space.refresh_from_db()
    produce()
    skipped = logs.exclude(pk=first.pk).get()
    assert (skipped.status, skipped.error, skipped.attempts, skipped.sent_at) == (
        "skipped", "notification_channel_module_disabled", 0, None)
    assert transport.call_count == 1
    history = snapshot((NotificationDeliveryLog.objects.filter(pk__in=[first.pk, skipped.pk]),))
    flip_module(space, channel, on=True)
    space.refresh_from_db()
    produce()
    fresh = logs.exclude(pk__in=[first.pk, skipped.pk]).get()
    assert (fresh.status, fresh.error, fresh.attempts, fresh.destination_id) == ("sent", "", 1, destination.pk)
    assert transport.call_count == 2
    assert snapshot((NotificationDeliveryLog.objects.filter(pk__in=[first.pk, skipped.pk]),)) == history
    assert snapshot((type(destination).objects.filter(pk=destination.pk),)) == credentials

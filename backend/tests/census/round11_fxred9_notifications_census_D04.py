"""Bounded retries and one-time effects in card and announcement workers."""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import Mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, SCENARIOS, key


def font_retry(invoke, case, patch):
    from apps.card_designs import font_fetch
    from apps.card_designs.models import CardFont

    end = case.bounds[1]
    patch.setattr(font_fetch, "catalogue", lambda: {"Proof family": {"weights": [400, 700]}})
    patch.setattr(font_fetch, "is_bundled", lambda family, weight: weight == 700)
    row = CardFont.objects.create(family="Proof family", weight=400, state="pending", error="previous")
    for at, expected in ((end - EDGE, []), (end, [400]), (end + EDGE, [400])):
        original = end - timedelta(minutes=15)
        CardFont.objects.filter(pk=row.pk).update(requested_at=original, error="previous")
        freeze(patch, at)
        assert invoke("Proof family") == expected
        row.refresh_from_db()
        assert (row.state, row.requested_at, row.error) == ("pending", at if expected else original,
                                                            "" if expected else "previous")
    assert list(CardFont.objects.values_list("weight", flat=True)) == [400]


def reconcile_design(invoke, case, patch):
    from apps.card_designs.models import CardDesign
    from apps.events import id_cards
    from apps.events.models import Event

    end = case.bounds[1]
    world = seed_world(case.now)
    event = Event.objects.create(makerspace=world.space, title="Design", starts_at=end - timedelta(hours=1),
                                 ends_at=end + timedelta(hours=1), status="published")
    design = CardDesign.objects.create(makerspace=world.space, event=event, domain="event_card", status="published",
                                        document={}, event_reconcile_due_at=end)
    reconcile = Mock(side_effect=[RuntimeError("temporary"), None])
    patch.setattr(id_cards, "reconcile_event", reconcile)
    freeze(patch, end - EDGE)
    invoke(design.pk)
    reconcile.assert_not_called()
    design.refresh_from_db()
    assert design.event_reconcile_due_at == end
    freeze(patch, end)
    invoke(design.pk)
    reconcile.assert_called_once_with(event.pk)
    design.refresh_from_db()
    retry = end + timedelta(minutes=15)
    assert design.event_reconcile_due_at == retry
    for at, count in ((retry - EDGE, 1), (retry, 2), (retry + EDGE, 2)):
        freeze(patch, at)
        invoke(design.pk)
        assert reconcile.call_count == count
        design.refresh_from_db()
        assert design.event_reconcile_due_at == (retry if count == 1 else None)


def announcement_pending(invoke, case, patch):
    from apps.integrations.models import EmailLog

    end = case.bounds[1]
    freeze(patch, end - timedelta(minutes=20))
    email = EmailLog.objects.create(to_email="census@example.test", subject="Census", status="pending")
    for at, expected in ((end - EDGE, email.pk), (end, "failed"), (end + EDGE, "failed")):
        deliveries = {"1": email.pk}
        invoke(deliveries, at)
        assert deliveries == {"1": expected}


def announcement_row(invoke, case, patch):
    from apps.integrations import dispatch
    from apps.space_controls.models import PlatformAnnouncement

    world, end = seed_world(case.now), case.bounds[1]
    send = Mock(return_value=NS(status="sent"))
    patch.setattr(dispatch, "dispatch_email", send)
    for at, due in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        row = PlatformAnnouncement.objects.create(title="Census", body="Mail", starts_at=end, send_email=True)
        send.reset_mock()
        assert invoke(row.pk, at) is due
        row.refresh_from_db()
        if due:
            send.assert_called_once()
            assert send.call_args.kwargs["recipient_id"] == world.actor.pk
            assert (row.email_sent_at, row.email_deliveries) == (at, {str(world.actor.pk): "sent"})
        else:
            send.assert_not_called()
            assert (row.email_sent_at, row.email_skipped_at) == (None, at)


def destination_test(invoke, case, patch):
    from apps.integrations import delivery_tests
    from apps.integrations.models_destinations import NotificationDestination

    world, end = seed_world(case.now), case.bounds[1]
    destination = NotificationDestination.objects.create(makerspace=world.space, channel="telegram", label="Desk",
                                                         telegram_chat_id="-1")
    patch.setattr(delivery_tests, "configuration_blocks", lambda space, channel: False)
    patch.setattr(delivery_tests, "_channel_configured", lambda space, channel, destination: True)
    reserve = Mock(side_effect=(True, False, True))
    patch.setattr(delivery_tests.limits, "reserve_notification_quota", reserve)
    for at, status, error in ((end - EDGE, "pending", ""), (end, "failed", "notification_quota_exceeded"),
                              (end + EDGE, "pending", "")):
        freeze(patch, at)
        row = invoke(world.space, destination, "Census probe")
        row.refresh_from_db()
        assert (row.status, row.error, row.quota_reserved_at) == (status, error, at if status == "pending" else None)
    assert reserve.call_count == 3


def messaging_consent(invoke, case, patch, *, public):
    from apps.integrations.messaging import consent
    from apps.integrations.models_messaging_consent import MessagingConsent, MessagingSuppression
    from tests.account_split.p1_helpers import staff
    from tests.integrations.reconciliation_helpers import sms_config, space

    end = case.bounds[1]
    for index, (at, lifted) in enumerate(((end - EDGE, False), (end, True), (end + EDGE, True))):
        fixture = f"d04-consent-{case.name}-{'public' if public else 'grant'}-{index}"
        tenant = space(fixture)
        phone_suffix = 60 + 6 * SCENARIOS.index(case) + (3 if public else 0) + index
        freeze(patch, end - timedelta(days=1))
        user, _ = staff(tenant, fixture, "space_manager", access_status="active",
                        phone_e164=f"+141555501{phone_suffix:02d}", phone_verified_at=end - timedelta(days=1))
        config = sms_config(tenant)
        config.sender_key = f"test-sender-{index}"
        config.save(update_fields=["sender_key"])
        sender = NS(sender_key=config.sender_key)
        freeze(patch, end)
        stop = MessagingSuppression.objects.create(channel="sms", sender_key=sender.sender_key,
            recipient_hash=consent.recipient_hash("phone", user.phone_e164), reason="inbound_stop")
        received = end + timedelta(seconds=5)

        def resolve(*args):
            freeze(patch, received)
            return sender

        patch.setattr(consent, "resolve_sender", resolve)
        if public:
            freeze(patch, at)
            invoke(user=user, makerspace_id=tenant.pk, channel="sms", action="opted_in")
        else:
            freeze(patch, received)
            invoke(user, tenant, "sms", "opted_in", "member_settings", sender, at)
        stop.refresh_from_db()
        assert stop.lifted_at == (received if lifted else None)
        receipt = MessagingConsent.objects.get(user=user, makerspace=tenant, channel="sms")
        assert (receipt.action, receipt.lifted_suppression_id) == ("opted_in", [stop.pk] if lifted else [])


def retry_destination(invoke, case, patch):
    from apps.integrations import dispatch_channels
    from apps.integrations.models import NotificationDeliveryLog

    world, end = seed_world(case.now), case.bounds[1]
    patch.setattr(dispatch_channels, "configuration_blocks", lambda space, channel: False)
    patch.setattr(dispatch_channels, "channel_module_blocks", lambda space, channel: False)
    reserve = Mock(return_value=True)
    patch.setattr(dispatch_channels.limits, "reserve_notification_quota", reserve)
    for at in (end - EDGE, end, end + EDGE):
        log = NotificationDeliveryLog.objects.create(makerspace=world.space, channel="telegram", status="failed",
                                                      error="temporary", feature="census", event="test")
        reserve.reset_mock()
        freeze(patch, at)
        assert invoke(world.actor, log, expected_generation=log.retry_generation).pk == log.pk
        freeze(patch, at + timedelta(minutes=1))
        assert invoke(world.actor, log, expected_generation=log.retry_generation).pk == log.pk
        log.refresh_from_db()
        assert (log.status, log.error, log.retry_generation, log.quota_reserved_at) == ("pending", "", 1, at)
        assert reserve.call_count == 1


def dispatch_destination(invoke, case, patch):
    from apps.integrations import dispatch_channels
    from apps.integrations.models_destinations import NotificationDestination

    world, end = seed_world(case.now), case.bounds[1]
    destination = NotificationDestination.objects.create(makerspace=world.space, channel="telegram", label="Desk",
                                                         telegram_chat_id="-1")
    patch.setattr(dispatch_channels, "configuration_blocks", lambda space, channel: False)
    patch.setattr(dispatch_channels, "channel_module_blocks", lambda space, channel: False)
    patch.setattr(dispatch_channels, "_channel_configured", lambda space, channel, destination=None: True)
    patch.setattr("apps.integrations.notification_catalog_sources.event_live", lambda *args: True)
    patch.setattr("apps.integrations.destinations.resolve_destinations", lambda *args: [destination])
    patch.setattr("apps.integrations.timing_dispatch.defer_log", lambda log, *, kind, **_more: False)
    patch.setattr("apps.integrations.mail_providers.outbox.enqueue_inline_allowed", lambda **kwargs: False)
    patch.setattr(dispatch_channels.limits, "reserve_notification_quota", Mock(side_effect=[True, False, True]))

    for at, admitted in ((end - EDGE, True), (end, False), (end + EDGE, True)):
        freeze(patch, at)
        log, = invoke(makerspace=world.space, channel="telegram", feature="census", event="test", text_body="Test")
        stored = type(log).objects.get(pk=log.pk)
        assert (stored.destination_id, stored.status, stored.error, stored.quota_reserved_at) == (
            destination.pk, "pending" if admitted else "failed", "" if admitted else "notification_quota_exceeded",
            at if admitted else None)


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("card_designs.font_fetch", "request_family", font_retry),
        ("card_designs.notifications", "design_published", reconcile_design),
        ("space_controls.announcements", "_resolve_pending", announcement_pending),
        ("space_controls.announcements", "_send_due_row", announcement_row),
        ("integrations.delivery_tests", "queue_destination_test", destination_test),
        ("integrations.messaging.consent", "_grant",
         lambda invoke, case, patch: messaging_consent(invoke, case, patch, public=False)),
        ("integrations.messaging.consent", "grant_consent",
         lambda invoke, case, patch: messaging_consent(invoke, case, patch, public=True)),
        ("integrations.delivery_services", "retry_delivery", retry_destination),
        ("integrations.dispatch_channels", "dispatch_channel", dispatch_destination),
    )
}
DATABASE_CASES = set(CASES)

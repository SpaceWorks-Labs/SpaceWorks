"""The registered watch reminder/outbox source revalidates privacy and rolls back failures."""
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_sources import SOURCES, source_eligible
from apps.inventory import availability, notify_me
from apps.inventory.models import InventoryProduct
from apps.inventory.models_watch import InventoryWatch
from apps.makerspaces.models import MakerspaceMembership
from apps.operations.reminder_registry import registered_sources
from apps.operations.reminder_types import ReminderMessage
from tests.inventory.qr_census_support_cx9_wp1r3c import actions, audit_cursor, rows, world
from tests.accounts.account_factories import make_membership

pytestmark = [pytest.mark.django_db, pytest.mark.area_public_inventory]


def test_real_watch_notification_and_reminder_registries_have_no_unreviewed_sources():
    sources = {key: source for key, source in SOURCES.items()
               if source.eligible.__module__ == "apps.inventory.notifications_p2"}
    # Threshold alerts belong to staff inventory; the other source is this public
    # area's sole personal delivery source. A new inventory source needs classification.
    assert set(sources) == {"inventory.threshold", "inventory.watch"}
    reminders = [source for source in registered_sources() if source.module == "public_inventory"]
    assert [(source.key, source.feature, source.dispatch) for source in reminders] == [
        ("inventory.back_available", "inventory.notify_when_back", notify_me.dispatch)]


def ready_watch(monkeypatch):
    space, actor, _, product, _, _ = world(False)
    make_membership(actor, space)
    product.available_quantity = product.total_quantity = product.issued_quantity = 0
    product.public_availability_mode = "status_only"
    product.storage_location = "PRIVATE-VAULT-975"
    product.save(update_fields=["available_quantity", "total_quantity", "issued_quantity",
                               "public_availability_mode", "storage_location"])
    watch = notify_me.subscribe(product, actor)
    availability.adjust_quantities(product, delta_available=1, delta_damaged=0, delta_lost=0,
        reason="Available again", actor=actor)
    watch.refresh_from_db()
    reminder = SimpleNamespace(subject=f"{watch.pk}:{watch.ready_at.isoformat()}", due_at=watch.ready_at)
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda pk: None)
    return space, actor, product, watch, reminder


@pytest.mark.parametrize("invalidated", ["none", "hidden", "private", "archived", "out_of_stock",
    "revoked_member", "restricted", "muted", "unsubscribed", "stale_revision"])
def test_registered_personal_watch_source_rechecks_every_live_disclosure_and_owner_condition(monkeypatch, invalidated):
    space, actor, product, watch, reminder = ready_watch(monkeypatch)
    now, cursor = timezone.now(), audit_cursor()
    message = notify_me.build(space, reminder, now, ZoneInfo("UTC"))
    assert message == ReminderMessage(product.name, "available", "An item you follow is available again.")
    for _ in range(2):
        assert notify_me.dispatch(space, reminder, message, now, ZoneInfo("UTC")) is None
    envelope = NotificationEnvelope.objects.get(source_kind="inventory.watch")
    assert (envelope.recipient_id, envelope.makerspace_id, envelope.audience) == (actor.pk, space.pk, "requester")
    assert actions(cursor) == ["inventory.watch_notified"]
    if invalidated in {"hidden", "private", "archived", "out_of_stock"}:
        changes = {"hidden": {"public_availability_mode": "hidden"}, "private": {"is_public": False},
                   "archived": {"is_archived": True}, "out_of_stock": {"available_quantity": 0}}[invalidated]
        InventoryProduct.objects.filter(pk=product.pk).update(**changes)
    elif invalidated in {"revoked_member", "muted"}:
        changes = {"status": "revoked"} if invalidated == "revoked_member" else {"receives_notifications": False}
        MakerspaceMembership.objects.filter(user=actor, makerspace=space).update(**changes)
    elif invalidated == "restricted":
        actor.access_status = "restricted"
        actor.save(update_fields=["access_status"])
    elif invalidated == "unsubscribed":
        InventoryWatch.objects.filter(pk=watch.pk).delete()
    elif invalidated == "stale_revision":
        InventoryWatch.objects.filter(pk=watch.pk).update(ready_at=now)
    assert source_eligible(envelope) is (invalidated == "none")
    assert NotificationEnvelope.objects.filter(source_kind="inventory.watch").count() == 1
    assert not NotificationEnvelope.objects.filter(source_kind="inventory.watch", audience="staff").exists()
    for secret in ("PRIVATE-VAULT-975", actor.email, "requester_name", "issued_quantity", "available_quantity"):
        if secret:
            assert secret not in envelope.message_body


def test_failed_watch_intent_persistence_rolls_back_notified_marker_and_audit(monkeypatch):
    space, actor, product, watch, reminder = ready_watch(monkeypatch)
    before = rows()
    monkeypatch.setattr("apps.inventory.notifications_p2.notify_watch", lambda *args: None)
    with pytest.raises(RuntimeError, match="Inventory watch intent could not be persisted[.]"):
        notify_me.dispatch(space, reminder, ReminderMessage("Meter", "available", "Available again"),
                           timezone.now(), ZoneInfo("UTC"))
    assert rows() == before
    assert NotificationEnvelope.objects.filter(source_kind="inventory.watch").count() == 0

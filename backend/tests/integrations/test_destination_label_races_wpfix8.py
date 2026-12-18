"""Destination uniqueness survives competing create/rename and DB constraint losers."""
import pytest
from django.db import connection, transaction
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from apps.admin_api.serializers_notification_destinations import save_destination
from apps.audit.models import AuditLog
from apps.integrations.models_destinations import NotificationDestination
from tests.fixed_roles.helpers import staff_account
from tests.inventory.test_creator_limit_concurrency_cx7 import callers
from tests.makerspaces.test_daily_delivery_creator_races_cx7 import race
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications,
              pytest.mark.area_telegram, pytest.mark.area_slack, pytest.mark.area_mattermost,
              pytest.mark.area_discord, pytest.mark.area_webhook]
CHANNELS = ["telegram", "slack", "mattermost", "discord", "webhook"]


def payload(channel, label):
    body = {"channel": channel, "label": label}
    if channel == "telegram":
        body["telegram_chat_id"] = "-100123456789"
    else:
        body["webhook_url"] = "https://8.8.8.8/wpfix8-private"
        if channel == "webhook":
            body["signing_secret"] = "wpfix8-private-signing-secret"
    return body


def setup(channel, surface, settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    space = make_space("wpfix8-destination-labels")
    space.enabled_modules = sorted(set(space.enabled_modules) | {channel})
    space.resource_limit_overrides = {"webhook_endpoints": None}
    space.save(update_fields=["enabled_modules", "resource_limit_overrides"])
    return space, callers(space, surface, settings, monkeypatch)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("methods", [("post", "post"), ("post", "put"), ("put", "put")])
def test_destination_create_and_rename_compete_for_one_label(surface, channel, methods, settings, monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    space, clients = setup(channel, surface, settings, monkeypatch)
    collection = reverse("admin-notification-destinations", args=[space.pk])
    urls, targets, retained = [], [], {}
    for index, method in enumerate(methods):
        if method == "post":
            urls.append(collection)
            targets.append(None)
        else:
            created = clients[index].post(collection, payload(channel, "Original " + str(index)), format="json")
            assert response_pair(created) == (201, None)
            pk = created.data["id"]
            urls.append(reverse("admin-notification-destination-detail", args=[space.pk, pk]))
            targets.append(pk)
            retained[pk] = NotificationDestination.objects.filter(pk=pk).values().get()
    before_audits = AuditLog.objects.filter(makerspace=space).count()
    body = payload(channel, "Competing label")
    results = race(lambda index: getattr(clients[index], methods[index])(urls[index], body, format="json"))
    losers = [index for index, result in enumerate(results) if result.status_code == 400]
    assert len(losers) == 1
    loser = losers[0]
    winner = 1 - loser
    assert response_pair(results[winner]) == (201 if methods[winner] == "post" else 200, None)
    assert response_pair(results[loser]) == (400, None)
    assert set(results[loser].data) == {"label"}
    assert [error.code for error in results[loser].data["label"]] == ["unique"]
    if targets[loser] is not None:
        assert NotificationDestination.objects.filter(pk=targets[loser]).values().get() == retained[targets[loser]]
    stored = NotificationDestination.objects.get(makerspace=space, channel=channel, label=body["label"])
    assert stored.pk == results[winner].data["id"]
    assert NotificationDestination.objects.filter(makerspace=space).count() == len(retained) + (methods[winner] == "post")
    if channel != "telegram":
        assert stored.get_webhook_url() == body["webhook_url"]
        assert stored.webhook_url != body["webhook_url"]
    if channel == "webhook":
        assert stored.get_signing_secret() == body["signing_secret"]
        assert stored.signing_secret != body["signing_secret"]
    assert AuditLog.objects.filter(makerspace=space).count() == before_audits + 1
    action = "notification.destination_created" if methods[winner] == "post" else "notification.destination_updated"
    assert AuditLog.objects.filter(makerspace=space).order_by("pk").last().action == action


@pytest.mark.parametrize("channel", CHANNELS)
def test_destination_can_keep_its_own_label_and_encrypted_credential(channel, settings, monkeypatch):
    space, clients = setup(channel, "browser", settings, monkeypatch)
    body = payload(channel, "Keep my label")
    response = clients[0].post(reverse("admin-notification-destinations", args=[space.pk]), body, format="json")
    assert response_pair(response) == (201, None)
    row = NotificationDestination.objects.get(pk=response.data["id"])
    encrypted = (row.webhook_url, row.signing_secret)
    body.pop("webhook_url", None)
    body.pop("signing_secret", None)
    updated = clients[0].put(reverse("admin-notification-destination-detail", args=[space.pk, row.pk]), body, format="json")
    assert response_pair(updated) == (200, None)
    row.refresh_from_db()
    assert (row.label, row.webhook_url, row.signing_secret) == (body["label"], *encrypted)
    assert NotificationDestination.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="notification.destination_updated").count() == 1


def test_destination_database_collision_keeps_outer_transaction_usable():
    space = make_space("wpfix8-destination-savepoint")
    NotificationDestination.objects.create(makerspace=space, channel="telegram", label="Same", telegram_chat_id="123")
    before = list(NotificationDestination.objects.order_by("pk").values())
    with transaction.atomic():
        duplicate = NotificationDestination(makerspace=space, channel="telegram", label="Same", telegram_chat_id="456")
        with pytest.raises(ValidationError) as caught:
            save_destination(duplicate)
        assert caught.value.status_code == 400
        assert set(caught.value.detail) == {"label"}
        assert [error.code for error in caught.value.detail["label"]] == ["unique"]
        assert list(NotificationDestination.objects.order_by("pk").values()) == before
    assert AuditLog.objects.filter(makerspace=space).count() == 0


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("method", ["get", "post"])
def test_visible_local_staff_without_configuration_authority_keep_exact_403(native, method):
    space = make_space("wpfix8-destination-visible")
    actor = staff_account(space, "wpfix8-handover", "handover")
    client = client_for(actor, space, native)
    before = list(AuditLog.objects.order_by("pk").values())
    with no_domain_writes():
        response = getattr(client, method)(reverse("admin-notification-destinations", args=[space.pk]),
            payload("telegram", "Forbidden") if method == "post" else {}, format="json")
    assert response_pair(response) == (403, "permission_denied")
    assert NotificationDestination.objects.filter(makerspace=space).count() == 0
    assert list(AuditLog.objects.order_by("pk").values()) == before

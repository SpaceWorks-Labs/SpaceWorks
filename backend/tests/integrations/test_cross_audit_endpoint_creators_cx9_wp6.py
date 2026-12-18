"""Zero endpoint capacity and exact credential/field/no-write contracts on three transports."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.integrations.models_destinations import NotificationDestination
from tests.inventory.test_creator_limit_concurrency_cx7 import callers
from tests.modules.switch_matrix_object_helpers import retained as retained_grants
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_webhook,
              pytest.mark.area_telegram, pytest.mark.area_slack, pytest.mark.area_mattermost,
              pytest.mark.area_discord]


@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
def test_zero_then_one_endpoint_slot_keeps_secret_private_and_refused_rows_absent(surface, settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    space = make_space("wp6-endpoint-zero")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"webhook"})
    space.resource_limit_overrides = {"webhook_endpoints": 0}
    space.save(update_fields=["enabled_modules", "resource_limit_overrides"])
    caller = callers(space, surface, settings, monkeypatch)[0]
    url = reverse("admin-notification-destinations", args=[space.pk])
    secret = "wp6-explicit-secret-never-readable"
    body = {"channel": "webhook", "label": "ورشة 🔧", "webhook_url": "https://8.8.8.8/hooks",
            "signing_secret": secret}
    before = list(AuditLog.objects.order_by("pk").values())
    refused = caller.post(url, body, format="json")
    assert (refused.status_code, refused.json()["code"]) == (409, "webhook_endpoints_quota_reached")
    assert NotificationDestination.objects.filter(makerspace=space).count() == 0
    assert list(AuditLog.objects.order_by("pk").values()) == before
    space.resource_limit_overrides = {"webhook_endpoints": 1}
    space.save(update_fields=["resource_limit_overrides"])
    response = caller.post(url, body, format="json")
    assert response.status_code == 201, response.data
    row = NotificationDestination.objects.get(makerspace=space)
    assert (response.data["id"], row.channel, row.label) == (row.pk, "webhook", body["label"])
    assert row.get_signing_secret() == secret
    assert row.signing_secret != secret
    assert row.get_webhook_url() == body["webhook_url"]
    assert row.webhook_url != body["webhook_url"]
    listing = caller.get(url)
    assert listing.status_code == 200
    for data in (response.data, listing.data[0]):
        assert data["credential_set"] is True and data["signing_secret_set"] is True
        assert set(data).isdisjoint({"webhook_url", "signing_secret", "previous_signing_secret"})
        assert secret not in str(data) and body["webhook_url"] not in str(data)
    assert AuditLog.objects.filter(makerspace=space, action="notification.destination_created").count() == 1


@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
@pytest.mark.parametrize("field,maximum", [("label", 80), ("signing_secret", 512)])
def test_endpoint_field_max_plus_one_is_exact_and_has_no_partial_write(surface, field, maximum, settings, monkeypatch):
    space = make_space("wp6-endpoint-field")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"webhook"})
    space.save(update_fields=["enabled_modules"])
    caller = callers(space, surface, settings, monkeypatch)[0]
    url = reverse("admin-notification-destinations", args=[space.pk])
    body = {"channel": "webhook", "label": "Max", "webhook_url": "https://8.8.8.8/hooks",
            "signing_secret": "x" * 16, field: "x" * maximum}
    accepted = caller.post(url, body, format="json")
    assert accepted.status_code == 201, accepted.data
    rows = list(NotificationDestination.objects.order_by("pk").values())
    audits = list(AuditLog.objects.order_by("pk").values())
    refused = caller.post(url, {**body, field: "x" * (maximum + 1)}, format="json")
    assert (refused.status_code, refused.json()) == (400, {
        field: [f"Ensure this field has no more than {maximum} characters."]})
    assert list(NotificationDestination.objects.order_by("pk").values()) == rows
    assert list(AuditLog.objects.order_by("pk").values()) == audits


@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
@pytest.mark.parametrize("channel", ["telegram", "slack", "mattermost", "discord", "webhook"])
def test_channel_creator_off_on_keeps_existing_ciphertext_and_restores_exact_payload(
        surface, channel, settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    space = make_space("wp6-channel-creator-cycle")
    space.enabled_modules = sorted(set(space.enabled_modules) | {channel})
    space.save(update_fields=["enabled_modules"])
    caller = callers(space, surface, settings, monkeypatch)[0]
    url = reverse("admin-notification-destinations", args=[space.pk])
    body = {"channel": channel, "label": "Retained destination"}
    if channel == "telegram":
        body["telegram_chat_id"] = "-100123456789"
    else:
        body["webhook_url"] = "https://8.8.8.8/private-channel"
        if channel == "webhook":
            body["signing_secret"] = "wp6-retained-channel-secret"
    # Labels are unique per space/channel. Keep a distinct existing destination
    # while probing the identical new-creation payload before/after reinstall.
    created = caller.post(url, {**body, "label": "Existing destination"}, format="json")
    assert created.status_code == 201, created.data
    row = NotificationDestination.objects.get(pk=created.data["id"])
    retained = NotificationDestination.objects.filter(pk=row.pk).values().get()
    space.enabled_modules.remove(channel)
    space.save(update_fields=["enabled_modules"])
    baseline = list(AuditLog.objects.order_by("pk").values())
    grants = retained_grants({})
    with no_domain_writes():
        refused = caller.post(url, body, format="json")
    assert (refused.status_code, refused.data["code"], refused.data["module"]) == (
        404, "module_disabled", channel)
    assert NotificationDestination.objects.filter(makerspace=space).count() == 1
    assert NotificationDestination.objects.filter(pk=row.pk).values().get() == retained
    assert list(AuditLog.objects.order_by("pk").values()) == baseline
    assert retained_grants({}) == grants
    # Configuration history stays inspectable while delivery is switched off.
    listing = caller.get(url)
    assert (listing.status_code, [entry["id"] for entry in listing.data]) == (200, [row.pk])
    assert set(listing.data[0]).isdisjoint({"webhook_url", "signing_secret", "previous_signing_secret"})
    space.enabled_modules.append(channel)
    space.save(update_fields=["enabled_modules"])
    restored = caller.post(url, body, format="json")
    assert restored.status_code == 201, restored.data
    second = NotificationDestination.objects.get(pk=restored.data["id"])
    assert (second.channel, second.label, second.telegram_chat_id) == (
        channel, body["label"], body.get("telegram_chat_id", ""))
    if channel != "telegram":
        assert second.get_webhook_url() == body["webhook_url"]
        assert second.webhook_url != body["webhook_url"]
    if channel == "webhook":
        assert second.get_signing_secret() == body["signing_secret"]
        assert second.signing_secret != body["signing_secret"]
    assert NotificationDestination.objects.filter(pk=row.pk).values().get() == retained
    assert NotificationDestination.objects.filter(makerspace=space).count() == 2
    assert AuditLog.objects.filter(makerspace=space, action="notification.destination_created").count() == 2


@pytest.mark.parametrize("native", [
    False,
    True,
], ids=["browser", "native"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_destination_collection_conceals_foreign_tenant_before_channel_switch(native, method):
    from tests.fixed_roles.helpers import staff_account
    from tests.modules.switch_matrix_object_helpers import client_for

    home, away = make_space("wp6-channel-target"), make_space("wp6-channel-outsider")
    actor = staff_account(away, "wp6-channel-foreign-manager", "space_manager")
    client = client_for(actor, away, native)
    body = {"channel": "webhook", "label": "Foreign attempt", "webhook_url": "https://8.8.8.8/private",
        "signing_secret": "wp6-foreign-never-written"}
    baseline = list(AuditLog.objects.order_by("pk").values())
    for installed in (True, False, True):
        home.enabled_modules = sorted((set(home.enabled_modules) | {"webhook"}) if installed
            else (set(home.enabled_modules) - {"webhook"}))
        home.save(update_fields=["enabled_modules"])
        url = reverse("admin-notification-destinations", args=[home.pk])
        grants = retained_grants({})
        with no_domain_writes():
            response = getattr(client, method)(url, body if method == "post" else {}, format="json")
        assert (response.status_code, response.data["code"]) == (
            (403, "permission_denied") if native else (404, "not_found"))
        assert NotificationDestination.objects.filter(makerspace=home).count() == 0
        assert list(AuditLog.objects.order_by("pk").values()) == baseline
        assert retained_grants({}) == grants


@pytest.mark.parametrize("method", ["post", "put"])
@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
@pytest.mark.parametrize("channel", ["telegram", "slack", "mattermost", "discord", "webhook"])
def test_duplicate_destination_label_is_typed_and_preserves_existing_credentials(
        surface, channel, method, settings, monkeypatch):
    space = make_space("wp6-duplicate-destination")
    space.enabled_modules = sorted(set(space.enabled_modules) | {channel})
    space.save(update_fields=["enabled_modules"])
    caller = callers(space, surface, settings, monkeypatch)[0]
    url = reverse("admin-notification-destinations", args=[space.pk])
    body = {"channel": channel, "label": "Duplicate destination"}
    if channel == "telegram":
        body["telegram_chat_id"] = "-100123456789"
    else:
        body["webhook_url"] = "https://8.8.8.8/private-channel"
        if channel == "webhook":
            body["signing_secret"] = "wp6-duplicate-channel-secret"
    created = caller.post(url, body, format="json")
    assert created.status_code == 201, created.data
    if method == "put":
        second = caller.post(url, {**body, "label": "Second destination"}, format="json")
        assert second.status_code == 201, second.data
        url = reverse("admin-notification-destination-detail", args=[space.pk, second.data["id"]])
    rows = list(NotificationDestination.objects.order_by("pk").values())
    audits = list(AuditLog.objects.order_by("pk").values())
    grants = retained_grants({})
    refused = getattr(caller, method)(url, body, format="json")
    assert (refused.status_code, [error.code for error in refused.data["label"]]) == (400, ["unique"])
    assert list(NotificationDestination.objects.order_by("pk").values()) == rows
    assert list(AuditLog.objects.order_by("pk").values()) == audits
    assert retained_grants({}) == grants

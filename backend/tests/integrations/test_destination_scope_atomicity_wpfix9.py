"""Scope refusals precede destination writes and preserve encrypted secret history."""
import pytest
from django.urls import reverse

from apps.admin_api import views_notification_destinations as views
from apps.admin_api.notification_scope import ScopeTargetError
from apps.audit.models import AuditLog
from apps.integrations.models_destinations import (
    DestinationCategoryScope, DestinationMachineScope, DestinationMachineTypeScope,
    NotificationDestination,
)
from apps.integrations.webhook_secrets import rotate_signing_secret
from apps.inventory.models import Category
from apps.machines.models import Machine, MachineType
from tests.integrations.test_destination_label_races_wpfix8 import payload, setup
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_webhook]
SCOPE_MODELS = (NotificationDestination, DestinationMachineTypeScope,
                DestinationMachineScope, DestinationCategoryScope, AuditLog)


def snapshot():
    return [list(model.objects.order_by("pk").values()) for model in SCOPE_MODELS]


def targets(space):
    kind = MachineType.objects.create(makerspace=space, slug="scope-type", name="Scope type")
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Scope machine")
    category = Category.objects.create(makerspace=space, slug="scope-category", name="Scope category")
    return {"machine_type_ids": kind, "machine_ids": machine, "category_ids": category}


def seeded(surface, settings, monkeypatch):
    space, clients = setup("webhook", surface, settings, monkeypatch)
    local = targets(space)
    scope = {key: [row.pk] for key, row in local.items()}
    collection = reverse("admin-notification-destinations", args=[space.pk])
    created = clients[0].post(collection, {**payload("webhook", "Original"), "scope": scope}, format="json")
    assert response_pair(created) == (201, None)
    row = NotificationDestination.objects.get(pk=created.data["id"])
    rotate_signing_secret(row)
    row.save()
    assert row.previous_signing_secret != ""
    assert row.previous_secret_valid_until is not None
    assert AuditLog.objects.filter(makerspace=space, action="notification.destination_created").count() == 1
    return space, clients[0], row, scope, local


def changed_body(scope):
    return {**payload("webhook", "Changed label"), "scope": scope,
            "webhook_url": "https://8.8.8.8/changed-private-url",
            "signing_secret": "wpfix9-changed-private-signing-secret", "is_active": False, "payload_version": 2}


@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
@pytest.mark.parametrize("method", ["post", "put"])
@pytest.mark.parametrize("field", ["machine_type_ids", "machine_ids", "category_ids"])
@pytest.mark.parametrize("invalid", ["unknown", "foreign"])
def test_destination_unknown_or_foreign_scope_refuses_before_any_write(
        surface, method, field, invalid, settings, monkeypatch):
    space, client, row, scope, local = seeded(surface, settings, monkeypatch)
    foreign = targets(make_space("wpfix9-foreign-scope"))
    model = type(local[field])
    bad_id = foreign[field].pk if invalid == "foreign" else model.objects.order_by("-pk").first().pk + 1000
    body = changed_body({**scope, field: [local[field].pk, bad_id]})
    collection = reverse("admin-notification-destinations", args=[space.pk])
    url = collection if method == "post" else reverse("admin-notification-destination-detail", args=[space.pk, row.pk])
    before = snapshot()
    encrypted = (row.webhook_url, row.signing_secret, row.previous_signing_secret, row.previous_secret_valid_until)

    with no_domain_writes():
        refused = getattr(client, method)(url, body, format="json")
    assert response_pair(refused) == (400, "invalid")
    assert refused.json() == {"detail": "Unknown scope target.", "unknown": [str(bad_id)], "code": "invalid"}
    assert snapshot() == before
    assert NotificationDestination.objects.filter(makerspace=space).count() == 1
    row.refresh_from_db()
    assert (row.webhook_url, row.signing_secret, row.previous_signing_secret, row.previous_secret_valid_until) == encrypted

    # Correcting only the scope admits the intended edit and audits it exactly once.
    body["scope"] = scope
    accepted = getattr(client, method)(url, body, format="json")
    assert response_pair(accepted) == (201 if method == "post" else 200, None)
    stored = NotificationDestination.objects.get(pk=accepted.data["id"])
    assert (stored.label, stored.is_active, stored.payload_version) == (body["label"], False, 2)
    assert (stored.get_webhook_url(), stored.get_signing_secret()) == (body["webhook_url"], body["signing_secret"])
    assert (stored.previous_signing_secret, stored.previous_secret_valid_until) == ("", None)
    assert accepted.data["scope"] == scope
    assert NotificationDestination.objects.filter(makerspace=space).count() == (2 if method == "post" else 1)
    assert AuditLog.objects.count() == len(before[-1]) + 1
    action = "notification.destination_created" if method == "post" else "notification.destination_updated"
    assert AuditLog.objects.order_by("pk").last().action == action


@pytest.mark.parametrize("method", ["post", "put"])
def test_destination_scope_failure_after_preflight_rolls_back_destination_links_and_credentials(
        method, settings, monkeypatch):
    space, client, row, scope, _local = seeded("browser", settings, monkeypatch)
    before = snapshot()

    def scope_disappeared(destination, _scope, _space):
        # Model a target disappearing between preflight and the shared link writer.
        destination.machine_scopes.all().delete()
        raise ScopeTargetError([scope["machine_ids"][0]])

    monkeypatch.setattr(views, "apply_scope", scope_disappeared)
    url = (reverse("admin-notification-destinations", args=[space.pk]) if method == "post" else
           reverse("admin-notification-destination-detail", args=[space.pk, row.pk]))
    response = getattr(client, method)(url, changed_body(scope), format="json")
    assert response_pair(response) == (400, "invalid")
    assert response.json()["unknown"] == [str(scope["machine_ids"][0])]
    assert snapshot() == before

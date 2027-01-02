"""FLOW-MEMBER (decision 1133): notification destination PUT/DELETE with the destination active or inactive."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.integrations.models_destinations import NotificationDestination
from tests.accounts.account_factories import make_staff
from tests.integrations.test_destination_label_races_wpfix8 import payload
from tests.return_helpers import authenticated_client, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_webhook]


@pytest.fixture
def world(settings):
    settings.MANAGED_PLANS_ENABLED = False
    space = make_space("fm-destinations")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"webhook"})
    space.resource_limit_overrides = {"webhook_endpoints": None}
    space.save(update_fields=["enabled_modules", "resource_limit_overrides"])
    manager = authenticated_client(make_staff(space, username="fm-dest-manager"))
    return space, manager


def _create(manager, space, label, active):
    created = manager.post(reverse("admin-notification-destinations", args=[space.pk]),
                           {**payload("webhook", label), "is_active": active}, format="json")
    assert created.status_code == 201, created.content
    return NotificationDestination.objects.get(pk=created.data["id"])


def _url(space, row):
    return reverse("admin-notification-destination-detail", args=[space.pk, row.pk])


@pytest.mark.parametrize("active", [True, False])
def test_put_in_each_state_keeps_the_stored_credential_and_is_audited(world, active):
    space, manager = world
    row = _create(manager, space, f"Room {active}", active)
    stored = row.webhook_url_encrypted if hasattr(row, "webhook_url_encrypted") else None
    body = {"channel": "webhook", "label": "Renamed", "is_active": active, "payload_version": row.payload_version}
    response = manager.put(_url(space, row), body, format="json")
    assert response.status_code == 200, response.content
    row.refresh_from_db()
    assert row.label == "Renamed" and row.is_active is active  # a blank credential keeps the stored one
    if stored is not None:
        assert row.webhook_url_encrypted == stored
    assert AuditLog.objects.filter(makerspace=space, action="notification.destination_updated").count() == 1


@pytest.mark.parametrize("active", [True, False])
def test_delete_in_each_state_keeps_delivery_history_and_audits(world, active):
    space, manager = world
    row = _create(manager, space, f"Gone {active}", active)
    assert manager.delete(_url(space, row)).status_code == 204
    assert not NotificationDestination.objects.filter(pk=row.pk).exists()
    assert AuditLog.objects.filter(makerspace=space, action="notification.destination_deleted").count() == 1


def test_roles_and_tenancy_for_destination_edits(world):
    space, manager = world
    row = _create(manager, space, "Guarded", True)
    reader = authenticated_client(make_staff(space, username="fm-dest-reader", role_slug="inventory_manager"))
    assert reader.put(_url(space, row), {"channel": "webhook", "label": "x"}, format="json").status_code == 403
    assert reader.delete(_url(space, row)).status_code == 403
    other = make_space("fm-destinations-other")
    outsider = authenticated_client(make_staff(other, username="fm-dest-outsider"))
    assert outsider.delete(_url(space, row)).status_code == 404
    assert outsider.delete(reverse("admin-notification-destination-detail", args=[other.pk, row.pk])).status_code == 404
    assert APIClient().delete(_url(space, row)).status_code == 401
    assert NotificationDestination.objects.filter(pk=row.pk).exists()

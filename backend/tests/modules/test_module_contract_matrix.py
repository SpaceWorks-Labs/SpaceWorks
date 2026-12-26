"""One positive and one own-key negative contract for every optional module.

Each positive case installs only core, the module under test, and its declared
dependencies. Each negative case keeps those dependencies but removes the module
itself, so a refusal cannot be blamed on an unrelated optional prerequisite.
"""

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.pii_access import open_grant
from apps.makerspaces.models import Makerspace
from apps.makerspaces.module_registry import (
    BY_KEY,
    core_module_keys,
    with_dependencies,
)
from apps.makerspaces.platform import module_enabled
from tests.modules.test_offstate_inventory import _exercise_surface
from tests.modules.test_offstate_machines import _machine, _printer_queue

pytestmark = pytest.mark.django_db

CORE = frozenset(core_module_keys())
OPTIONAL = tuple(sorted(set(BY_KEY) - CORE))


def _space(module_key, state, modules):
    label = module_key.replace("_", "-")
    return Makerspace.objects.create(
        name=f"contract-{label}-{state}",
        slug=f"contract-{label}-{state}",
        enabled_modules=sorted(modules),
        public_inventory_enabled=True,
    )


def _actor(module_key, state):
    username = f"contract-{module_key}-{state}"
    if module_key == "membership":
        return User.objects.create_user(
            username=username, email=f"{username}@example.test",
            access_status=User.AccessStatus.ACTIVE, email_verified_at=timezone.now(),
        )
    return User.objects.create_superuser(
        username=username,
        email=f"{username}@example.test",
        display_name="Module contract probe",
        role=User.Role.SUPERADMIN,
        is_staff=True,
        is_superuser=True,
        access_status=User.AccessStatus.ACTIVE,
        email_verified_at=timezone.now(),
    )


def _client(actor):
    client = APIClient()
    client.force_authenticate(actor)
    return client


def _inventory_probe(module_key):
    return lambda space, client: _exercise_surface(module_key, space, client)


def _guest_handover(space, client):
    return client.get(
        reverse("hardware_requests:guest-admin-active-loans", args=[space.pk])
    )


def _reports(space, client):
    return client.get(reverse("analytics-summary", args=[space.pk]))


def _qr_print_batches(space, client):
    return client.post(
        reverse("qr-print-batches", args=[space.pk]),
        {"title": "Contract labels"},
        format="json",
    )


def _machines(space, client):
    return client.get(reverse("admin-machine-types", args=[space.pk]))


def _machine_service(space, client):
    return client.get(
        reverse("admin-machine-service-request-list-create", args=[space.pk])
    )


def _printing(space, client):
    _printer_queue(space)
    return client.get(reverse("public-printer-service-queues", args=[space.slug]))


def _events(space, client):
    return client.get(reverse("admin-event-list-create", args=[space.pk]))


def _bookings(space, client):
    return client.get(reverse("admin-bookable-space-list-create", args=[space.pk]))


def _maintenance(space, client):
    machine = _machine(space, suffix="contract")
    return client.get(
        reverse(
            "admin-maintenance-log-list-create",
            kwargs={"makerspace_id": space.pk, "machine_id": machine.pk},
        )
    )


def _membership(space, client):
    return client.post(
        reverse("public-membership-request", args=[space.slug]), {}, format="json"
    )


def _notifications(space, client):
    return client.get(
        reverse("notifications:notifications-list", args=[space.pk])
    )


def _telegram(space, client):
    if module_enabled(space, "telegram"):  # the test alert carries names, so it asks for the window; switched off it is refused first
        open_grant(client.handler._force_user, space, "Contract probe of the test alert")
    return client.post(
        reverse("telegram-test-alert"),
        {"makerspace_id": space.pk, "message": "Contract probe"},
        format="json",
    )


def _devices(space, client):
    return client.get(reverse("devices:admin-device-list", args=[space.pk]))


def _presence(space, client):
    return client.get(reverse("public-presence-now", args=[space.slug]))


def _messaging_settings(space, client):
    return client.get(reverse("messaging-settings", args=[space.pk]))


def _shop(space, client):
    return client.get(reverse("admin-shop-products", args=[space.pk]))


def _analytics(space, client):
    return client.get(reverse("admin-makerspace-analytics", args=[space.pk]))


# A None value is intentional: it keeps an unverified surface visible as a per-module
# skip instead of silently pretending the registry entry has a contract probe.
PROBES = {
    "analytics": _analytics,
    "asset_units": _inventory_probe("asset_units"),
    "bookings": _bookings,
    "bulk_import": _inventory_probe("bulk_import"),
    "containers": _inventory_probe("containers"),
    "devices": _devices,
    "discord": None,
    "email": None,
    "event_reimbursements": None,
    "events": _events,
    "guest_handover": _guest_handover,
    "machine_service": _machine_service,
    "machines": _machines,
    "mattermost": None,
    "member_accounts": None,
    "membership": _membership,
    "mobile": None,
    "notifications": _notifications,
    "payments": None,
    "presence": _presence,
    "qr_print_batches": _qr_print_batches,
    "reports": _reports,
    "shop": _shop,
    "slack": None,
    "sms": _messaging_settings,
    "stock_transfers": _inventory_probe("stock_transfers"),
    "stocktake": _inventory_probe("stocktake"),
    "telegram": _telegram,
    "webhook": None,
    "whatsapp": _messaging_settings,
}


def _probe_or_skip(module_key):
    probe = PROBES[module_key]
    if probe is None:
        pytest.skip(f"{module_key}: no cheap verified primary-surface probe yet")
    return probe


@pytest.mark.parametrize("module_key", OPTIONAL)
def test_optional_module_primary_surface_works_with_only_its_dependencies(module_key):
    probe = _probe_or_skip(module_key)
    modules = CORE | with_dependencies({module_key})
    space = _space(module_key, "on", modules)

    response = probe(space, _client(_actor(module_key, "on")))

    assert 200 <= response.status_code < 300, (
        f"{module_key} positive probe: {response.status_code} {response.data}"
    )


@pytest.mark.parametrize("module_key", OPTIONAL)
def test_optional_module_primary_surface_refuses_when_only_its_key_is_absent(module_key):
    probe = _probe_or_skip(module_key)
    modules = CORE | (with_dependencies({module_key}) - {module_key})
    space = _space(module_key, "off", modules)

    response = probe(space, _client(_actor(module_key, "off")))

    assert response.status_code >= 400, (
        f"{module_key} negative probe unexpectedly returned {response.status_code}"
    )
    if module_key == "bookings":
        assert (response.status_code, response.data["code"], response.data["module"]) == (
            404, "module_disabled", "bookings",
        )
    elif module_key == "presence":
        # The public presence surface conceals an unavailable tenant/module with 404.
        assert response.status_code == 404
    else:
        assert module_key in str(response.data).lower(), (
            f"{module_key} surface refused without naming its own key: {response.data}"
        )


def test_probe_registry_covers_every_optional_module_key():
    assert set(PROBES) == set(OPTIONAL)
    assert "printing" not in PROBES  # retired into machine_service (decision 340b)


@pytest.mark.parametrize("state", ["on", "off"])
def test_public_print_queue_is_a_machine_service_surface(state):
    # Decision 340b: the 3D print queue (formerly the `printing` module) follows machine_service.
    modules = CORE | {"machine_service"} if state == "on" else CORE
    space = _space("printing-fold", state, modules)

    response = _printing(space, _client(_actor("machine_service", state)))

    if state == "on":
        assert 200 <= response.status_code < 300, response.data
    else:
        assert response.status_code >= 400
        assert "machine_service" in str(response.data).lower()

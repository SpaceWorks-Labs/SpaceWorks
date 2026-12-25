"""unit-scope-wider-3 round 2, F1 to F4 (decisions 2296, 2311, 2325): what every unit's machines share is whole-space.

The safety profile and the printer connection of a machine type, the configuration and webhook of a working adapter,
and a printer that is bound to a machine.
"""
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.devices import (services_adapter_config as config, services_adapter_profile as profiles,
                          services_adapter_webhook as webhook, services_integration_bindings as integrations,
                          services_printer_bindings as printers, shared_authority)
from apps.devices.models import (AdapterConfigVersion, AdapterTypeProfile, AdapterWebhook, Device,
                                 MachineTypeIntegration, PrinterDeviceBinding, PrinterJob)
from apps.machines.models import Machine
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, limits, refused  # noqa: F401
from tests.devices.helpers import create_device, enroll
from tests.devices.printer_helpers import printer_case
from tests.devices.test_integration_binding import _printer_type
from tests.fixed_roles.helpers import staff_account
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.return_helpers import authenticated_client
from tests.unit_scope_helpers import also_member, confine, refused as refused_response, units

DEVICES = rbac.Action.MANAGE_DEVICES


def test_each_shared_write_asks_for_the_whole_space_before_it_changes_anything(limits, monkeypatch):  # noqa: F811
    device = Device(kind="adapter", status="active", makerspace_id=SPACE.pk)
    monkeypatch.setattr(shared_authority, "scoped_adapter", lambda *_a, **_k: device)
    monkeypatch.setattr(profiles, "authorize_staff", lambda *_a: None)
    monkeypatch.setattr(integrations, "scoped_integration", lambda _actor, pk: NS(pk=pk, makerspace_id=SPACE.pk))
    identity = NS(values=lambda *_a: NS(first=lambda: {"makerspace_id": SPACE.pk, "device_id": device.pk}))
    monkeypatch.setattr(printers, "scope_printers", lambda *_a: NS(filter=lambda **_k: identity))
    monkeypatch.setattr(printers, "lock_tenant", lambda _pk: SPACE)
    for module in (webhook, printers):
        monkeypatch.setattr(module, "transaction", NS(atomic=nullcontext))
    limits.narrow = {DEVICES}
    for call, args in (
        (profiles.set_profile, (SPACE.pk, 5, {"max_session_minutes": 1})),
        (config.push, (device.pk, {"speed": 2})),
        (webhook.set_webhook, (device.pk, "https://hooks.example.com/a")),
        (webhook.rotate, (device.pk,)),
        (webhook.disable, (device.pk,)),
        (integrations.update_integration, (1, {"enabled": True})),
        (integrations.delete_integration, (1,)),
        (printers.update_binding, (1, {"enabled": False})),
        (printers.delete_binding, (1,)),
    ):
        assert refused(call, ACTOR, *args), call.__name__
    assert refused(integrations.create_integration, ACTOR, SPACE.pk, None, kind="printer_agent", enabled=False,
                   config_schema_version=1)


def test_a_new_adapter_that_serves_nobody_stays_open_and_whole_space_staff_pass(limits, monkeypatch):  # noqa: F811
    device = Device(kind="adapter", status="pending", makerspace_id=SPACE.pk)
    monkeypatch.setattr(shared_authority, "scoped_adapter", lambda *_a, **_k: device)
    monkeypatch.setattr(shared_authority.AdapterBinding, "objects", NS(filter=lambda **_k: NS(exists=lambda: False)))
    limits.narrow = {DEVICES}
    assert shared_authority.adapter_to_change(ACTOR, device.pk) is device
    limits.narrow, device.status = set(), "active"
    assert shared_authority.adapter_to_change(ACTOR, device.pk) is device


def _rows(*models):
    """Everything the writes could have changed, and how much was audited."""
    return ([list(model.objects.order_by("pk").values()) for model in models],
            AuditLog.objects.filter(action__startswith="devices.").count())


@pytest.mark.django_db(transaction=True)
def test_the_type_profile_the_configuration_the_webhook_and_the_type_connection(monkeypatch):
    monkeypatch.setattr(webhook, "_clean_url", lambda url: url)  # the real one asks the DNS
    case = adapter_case("wider3-shared")
    space, device, boss = case["space"], case["device"], case["client"]
    AdapterWebhook.objects.create(device=device, makerspace=space, url="https://hooks.example.com/a",
                                  created_by=case["manager"])
    printer = _printer_type()
    MachineTypeIntegration.objects.create(makerspace=space, machine_type=printer, kind="printer_agent",
                                          created_by=case["manager"])
    user = staff_account(space, "wider3-shared-lead")
    inside, _outside = units(space)
    also_member(space, user, inside)
    confine(space, user, inside)
    lead = authenticated_client(user)
    profile = reverse("devices:admin-adapter-type-profile", args=[space.pk, case["machine"].machine_type_id])
    versions = reverse("devices:admin-adapter-config-versions", args=[device.pk])
    hook = reverse("devices:admin-adapter-webhook", args=[device.pk])
    connections = reverse("devices:admin-machine-type-integration-list", args=[space.pk, printer.pk])

    def write(api):
        """The answers in one order that a second run can repeat."""
        agent = MachineTypeIntegration.objects.get(makerspace=space, machine_type=printer)
        detail = reverse("devices:admin-machine-type-integration-detail", args=[agent.pk])
        send = lambda method, path, body=None: getattr(api, method)(path, body, format="json")
        yield send("put", profile, {"max_session_minutes": 30})
        yield send("post", versions, {"config": {"speed": 2}})
        yield send("put", hook, {"url": "https://hooks.example.com/b"})
        yield send("post", reverse("devices:admin-adapter-webhook-rotate", args=[device.pk]), {})
        yield send("delete", hook)
        yield send("patch", detail, {"enabled": True})
        yield send("delete", detail)
        yield send("post", connections, {"kind": "printer_agent"})

    models = (AdapterTypeProfile, AdapterConfigVersion, AdapterWebhook, MachineTypeIntegration)
    before = _rows(*models)
    assert [refused_response(answer) for answer in write(lead)] == [True] * 8
    assert _rows(*models) == before
    assert [lead.get(path).status_code for path in (profile, versions, hook, connections)] == [200] * 4

    done = [200, 201, 200, 200, 204, 200, 204, 201]
    assert [answer.status_code for answer in write(boss)] == done
    space.staff_unit_scope_rows.all().delete()
    assert [answer.status_code for answer in write(lead)] == done


@pytest.mark.django_db(transaction=True)
def test_a_limited_manager_configures_a_new_adapter_until_it_serves_somebody():
    case = adapter_case("wider3-new")
    space = case["space"]
    user = staff_account(space, "wider3-new-lead")
    confine(space, user, units(space)[0])
    lead = authenticated_client(user)
    fresh = create_device(lead, space, kind="adapter", name="New bridge")["device"]
    push = lambda device: lead.post(reverse("devices:admin-adapter-config-versions", args=[device]),
                                    {"config": {"speed": 2}}, format="json")
    assert push(fresh["id"]).status_code == 201
    assert refused_response(push(case["device"].pk))


@pytest.mark.django_db(transaction=True)
def test_a_bound_printer_is_protected_like_a_working_adapter_and_a_label_printer_is_not():
    case = printer_case("wider3-printer")
    space, device, binding, boss = case["space"], case["device"], case["binding"], case["client"]
    user = staff_account(space, "wider3-printer-lead")
    lead = authenticated_client(user)
    start = reverse("devices:admin-device-enrollment-create", args=[device.pk])
    detail = reverse("devices:admin-printer-binding-detail", args=[binding.pk])
    create = reverse("devices:admin-printer-binding-list", args=[space.pk])
    opened = lead.post(start, {}, format="json")  # before the limit: allowed
    assert opened.status_code == 201, opened.data
    confine(space, user, units(space)[0])
    fresh = create_device(boss, space, name="Second printer")
    assert enroll(fresh["enrollment"])[0].status_code == 200
    kind = case["machine"].machine_type
    own = Machine.objects.create(makerspace=space, machine_type=kind, name="Own", created_by=user)
    theirs = Machine.objects.create(makerspace=space, machine_type=kind, name="Theirs", created_by=case["actor"])
    bind = lambda api, machine: api.post(create, {"device_id": fresh["device"]["id"], "machine_id": machine.pk},
                                         format="json")

    before = _rows(PrinterDeviceBinding, PrinterJob, Device)
    for answer in (lead.post(start, {}, format="json"), lead.patch(detail, {"enabled": False}, format="json"),
                   lead.patch(detail, {"auto_apply_terminal": True}, format="json"), lead.delete(detail),
                   lead.post(reverse("devices:admin-device-revoke", args=[device.pk]), {}, format="json"),
                   bind(lead, theirs), bind(lead, case["machine"])):
        assert refused_response(answer), answer.data
    assert _rows(PrinterDeviceBinding, PrinterJob, Device) == before
    assert enroll(opened.data)[0].status_code >= 400  # opened before the limit
    device.refresh_from_db()
    assert device.key_version == case["principal"].key_version

    listing = reverse("devices:admin-device-list", args=[space.pk])
    shown = {row["name"]: row["whole_space_only"] for row in lead.get(listing).json()["results"]}
    assert shown == {device.name: True, "Second printer": False}
    label = create_device(lead, space, kind="label_printer", name="Labels")["device"]
    assert lead.post(reverse("devices:admin-device-enrollment-create", args=[label["id"]]), {},
                     format="json").status_code == 201
    assert bind(lead, own).status_code == 201

    assert boss.patch(detail, {"auto_apply_terminal": True}, format="json").status_code == 200
    space.staff_unit_scope_rows.all().delete()
    assert lead.post(start, {}, format="json").status_code == 201
    assert lead.delete(detail).status_code == 204

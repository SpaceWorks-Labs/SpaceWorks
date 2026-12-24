"""unit-scope-wider-3 L1 (decision 2311): who may decide which machines an adapter runs.

Moving a machine to another adapter, or revoking the adapter that runs it, reaches every unit's jobs just as
a new key does (S4). Staff limited to one unit bind their unit's machine only while no working adapter has it.
"""
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.devices import services_adapter_admin as admin, services_identity as identity
from apps.devices.models import AdapterBinding, Device
from apps.machines.models import Machine
from apps.makerspaces import staff_limits
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, limits, refused  # noqa: F401
from tests.fixed_roles.helpers import staff_account
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.return_helpers import authenticated_client
from tests.unit_scope_helpers import confine, refused as refused_response, units

DEVICES = rbac.Action.MANAGE_DEVICES


def test_a_limited_manager_binds_only_the_units_machine_that_no_working_adapter_runs(monkeypatch):
    state = NS(people={3, 4}, working=False)
    monkeypatch.setattr(staff_limits, "visible_user_ids", lambda actor, space_id, action: state.people)
    monkeypatch.setattr(admin.AdapterBinding, "objects", NS(filter=lambda **_k: NS(exists=lambda: state.working)))
    own, theirs, nobodys = (Machine(created_by_id=pk) for pk in (4, 9, None))
    ask = lambda machine: admin.require_bind_in_unit(ACTOR, SPACE.pk, machine)
    ask(own)
    for machine in (theirs, nobodys, None):  # None: a door, a storage location or the space itself
        assert refused(ask, machine)
    state.working = True
    assert refused(ask, own)
    state.people = None  # whole-space staff
    for machine in (own, theirs, nobodys, None):
        ask(machine)


def test_changing_a_binding_or_revoking_a_working_adapter_needs_the_whole_space(limits, monkeypatch):  # noqa: F811
    device = Device(kind="adapter", status="active", makerspace_id=SPACE.pk)
    for module in (admin, identity):
        monkeypatch.setattr(module, "transaction", NS(atomic=nullcontext))
        monkeypatch.setattr(module, "lock_tenant", lambda _pk: SPACE)
    monkeypatch.setattr(identity, "_device_makerspace_id", lambda _pk: SPACE.pk)
    monkeypatch.setattr(identity, "require_staff_device_management", lambda *_a: None)
    monkeypatch.setattr(identity.Device, "objects", NS(select_for_update=lambda: NS(get=lambda **_k: device)))
    monkeypatch.setattr("apps.devices.adapter_access.scoped_binding", lambda _actor, pk: NS(pk=pk, makerspace_id=SPACE.pk))
    limits.narrow = {DEVICES}
    assert refused(admin.unbind, ACTOR, NS(pk=1, makerspace_id=SPACE.pk))
    assert refused(admin.set_config, ACTOR, 1, {})
    assert refused(identity.revoke_device, ACTOR, device.pk)
    assert device.status == "active"


@pytest.mark.django_db(transaction=True)
def test_the_routes_keep_the_working_adapter_and_let_the_unit_bind_its_own_machine():
    case = adapter_case("wider3-bind")
    space, device, boss = case["space"], case["device"], case["client"]
    shared = AdapterBinding.objects.get(pk=case["binding_id"])
    user = staff_account(space, "wider3-bind-lead")
    confine(space, user, units(space)[0])
    lead = authenticated_client(user)
    own = Machine.objects.create(makerspace=space, machine_type=shared.machine.machine_type, name="Own", created_by=user)
    theirs = Machine.objects.create(makerspace=space, machine_type=shared.machine.machine_type, name="Theirs")
    create = reverse("devices:admin-adapter-binding-create", args=[device.pk])
    detail = reverse("devices:admin-adapter-binding-detail", args=[shared.pk])
    revoke = reverse("devices:admin-device-revoke", args=[device.pk])
    body = lambda machine: {"target_type": "machine", "machine_id": machine.pk, "capabilities": ["control"]}

    for answer in (lead.delete(detail), lead.post(revoke, {}, format="json"), lead.post(create, body(theirs), format="json")):
        assert refused_response(answer)
    device.refresh_from_db()
    assert device.status == "active" and AdapterBinding.objects.filter(pk=shared.pk).exists()
    assert not AdapterBinding.objects.filter(machine=theirs).exists()

    bound = lead.post(create, body(own), format="json")
    assert bound.status_code == 201, bound.data
    assert boss.delete(detail).status_code == 204
    assert boss.post(revoke, {}, format="json").status_code == 200

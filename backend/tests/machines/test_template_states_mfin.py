"""MACH-FINISH: a deactivated machine-type template (its closed state) against the apply and delete routes."""
import pytest

from apps.machines.models_consumable_profiles import MachineTypeConsumable, MachineTypeTemplate
from apps.machines.template_spec import builtin_templates
from tests.machines.route_support_cx11b_g2 import command, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]
SPEC = {"version": 1, "consumables": [{"key": "paper", "name": "Paper", "kind": "material", "unit": "sheet", "record_by": ["staff"]}]}


def _template(w, *, active):
    return MachineTypeTemplate.objects.create(makerspace=w.space, key="mfin_template", name="Retained template",
                                              spec=SPEC, is_active=active)


def test_applying_an_inactive_template_is_refused_and_an_active_one_adds_its_consumable():
    w = world(False)
    row = _template(w, active=False)
    body = {"machine_type_id": w.machine_type.pk}
    closed = command(w.client, "machine-type-template-apply", "post", [w.space.pk, row.key], body)
    assert (closed.status_code, getattr(closed, "data", {}).get("code")) == (404, "not_found"), (closed.status_code, closed.data)
    assert not MachineTypeConsumable.objects.filter(machine_type=w.machine_type, key="paper").exists()
    MachineTypeTemplate.objects.filter(pk=row.pk).update(is_active=True)
    opened = command(w.client, "machine-type-template-apply", "post", [w.space.pk, row.key], body)
    assert opened.status_code == 200, (opened.status_code, opened.data)
    assert MachineTypeConsumable.objects.filter(machine_type=w.machine_type, key="paper").exists()


def test_deleting_an_inactive_template_is_a_204_and_removes_the_row():
    w = world(False)
    row = _template(w, active=False)
    response = command(w.client, "machine-type-template-detail", "delete", [w.space.pk, row.key])
    assert response.status_code == 204, (response.status_code, getattr(response, "data", None))
    assert not MachineTypeTemplate.objects.filter(pk=row.pk).exists()


def test_saving_a_copy_never_overwrites_a_template_or_shadows_a_built_in():
    """screens-02b F2: a second "Duplicate as new" with the same name took the first copy's place."""
    w = world(False)
    body = {"key": "laser_cutter_copy", "name": "First copy", "spec": SPEC, "create_only": True}
    first = command(w.client, "machine-type-templates", "post", [w.space.pk], body)
    assert first.status_code == 201, (first.status_code, first.data)
    assert "create_only" not in first.data
    second = command(w.client, "machine-type-templates", "post", [w.space.pk], {**body, "name": "Second copy"})
    assert (second.status_code, second.data.get("code")) == (409, "template_exists"), (second.status_code, second.data)
    assert MachineTypeTemplate.objects.get(makerspace=w.space, key="laser_cutter_copy").name == "First copy"
    built_in = command(w.client, "machine-type-templates", "post", [w.space.pk],
                       {**body, "key": next(iter(builtin_templates()))})
    assert (built_in.status_code, built_in.data.get("code")) == (409, "template_exists")
    # Editing that copy (no flag) still updates it in place, as before.
    edited = command(w.client, "machine-type-templates", "post", [w.space.pk],
                     {"key": "laser_cutter_copy", "name": "Renamed", "spec": SPEC})
    assert edited.status_code == 200, (edited.status_code, edited.data)
    assert MachineTypeTemplate.objects.get(makerspace=w.space, key="laser_cutter_copy").name == "Renamed"

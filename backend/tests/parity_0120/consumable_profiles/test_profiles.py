"""Editing a machine type's consumable profile: validation, stock links, authority, audit (decision 341)."""
import pytest
from django.http import Http404
from django.urls import reverse
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.audit.models import AuditLog
from apps.machines import consumable_profile_services as profiles
from apps.machines.models import MachineType
from apps.machines.models_consumable_profiles import MachineTypeConsumable
from tests.accounts.account_factories import make_membership
from tests.machines.eta_helpers import owner
from tests.return_helpers import make_product

from .helpers import D, client, define, manager, pool, running_job, world

pytestmark = pytest.mark.django_db


def test_space_manager_adds_a_consumable_with_units_attributes_and_price():
    w = world("cp-add")
    row = define(w, "sheet", attributes={"material": ["Plywood", "MDF"], "thickness": []}, required=True,
                 estimate_by="staff", unit_price=D("2.500"))
    assert (row.unit, row.kind, row.required, row.unit_price) == ("sheet", "material", True, D("2.5"))
    assert AuditLog.objects.filter(action="machine_type_consumable.created", makerspace=w.space).count() == 1


@pytest.mark.parametrize("bad", [
    {"key": "Sheet"}, {"key": "sheet_id"}, {"unit": "furlong"}, {"kind": "magic"}, {"record_by": []},
    {"record_by": ["robot"]}, {"estimate_by": "oracle"}, {"attributes": {"weight": []}},
    {"attributes": {"material": ["PLA", "pla"]}},
])
def test_invalid_definitions_are_refused(bad):
    w = world("cp-bad")
    with pytest.raises(ValidationError):
        define(w, **{"key": "sheet", **bad})


def test_duplicate_key_is_refused_per_space_and_type():
    w = world("cp-dup")
    define(w, "sheet")
    with pytest.raises(ValidationError):
        define(w, "sheet")


def test_stock_link_must_match_the_unit_and_the_space():
    w = world("cp-stock")
    grams = pool(w, unit="grams")
    with pytest.raises(ValidationError) as wrong_unit:
        define(w, "sheet", unit="sheet", consumable_pool=grams)
    assert type(wrong_unit.value) is ValidationError
    assert wrong_unit.value.get_codes() == {"consumable_pool": ["invalid"]}
    assert define(w, "filament", unit="kg", consumable_pool=grams).consumable_pool_id == grams.pk
    item = make_product(w.space, "Copper board")
    with pytest.raises(ValidationError):
        define(w, "board_area", unit="cm2", product=item)
    with pytest.raises(ValidationError):
        define(w, "both", unit="piece", product=item, consumable_pool=pool(w))
    foreign_pool = pool(world("cp-stock-other"))
    # Decisions 625/733/1085 conceal a foreign stock id like a missing one.
    with pytest.raises(NotFound) as foreign_link:
        define(w, "foreign", unit="piece", consumable_pool=foreign_pool)
    assert type(foreign_link.value) is NotFound

    url = reverse("machine-type-consumables", args=[w.space.pk, w.kind.pk])
    staff = client(w.staff)
    body = {"key": "stock_link", "name": "Stock link", "kind": "material", "record_by": ["staff"]}
    invalid = staff.post(url, {**body, "unit": "sheet", "consumable_pool": grams.pk}, format="json")
    assert invalid.status_code == 400
    assert [error.code for error in invalid.data["consumable_pool"]] == ["invalid"]

    body["unit"] = "piece"
    foreign = staff.post(url, {**body, "consumable_pool": foreign_pool.pk}, format="json")
    missing = staff.post(url, {**body, "consumable_pool": foreign_pool.pk + 1000}, format="json")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json()["code"] == missing.json()["code"] == "not_found"
    assert foreign.content == missing.content


def test_update_changes_fields_but_a_used_unit_is_frozen():
    w = world("cp-upd")
    row = define(w, "sheet")
    profiles.update(w.staff, row, {"name": "Plywood sheet", "required": True})
    row.refresh_from_db()
    assert row.name == "Plywood sheet" and row.required
    job, _ = running_job(w)
    from apps.machines.consumable_usage import record_actuals
    record_actuals(job, w.staff, [{"key": "sheet", "quantity": 1}], source="staff")
    with pytest.raises(ValidationError):
        profiles.update(w.staff, row, {"unit": "piece"})


def test_remove_deletes_an_unused_row_and_switches_off_a_used_one():
    w = world("cp-rm")
    unused, used = define(w, "spare"), define(w, "sheet")
    job, _ = running_job(w)
    from apps.machines.consumable_usage import record_actuals
    record_actuals(job, w.staff, [{"key": "sheet", "quantity": 2}], source="staff")
    assert profiles.remove(w.staff, unused) == "deleted"
    assert profiles.remove(w.staff, used) == "deactivated"
    used.refresh_from_db()
    assert not used.is_active and not MachineTypeConsumable.objects.filter(pk=unused.pk).exists()


def test_machine_manager_edits_only_types_their_scope_covers():
    w = world("cp-scope")
    other = MachineType.objects.create(makerspace=w.space, slug=f"{w.space.slug}-mill", name="Mill")
    scoped = manager(w, w.kind)
    space, kind = profiles.space_and_type(scoped, w.space.pk, w.kind.pk, write=True)
    assert kind == w.kind
    with pytest.raises(PermissionDenied):
        profiles.space_and_type(scoped, w.space.pk, other.pk, write=True)
    with pytest.raises(NotFound):
        profiles.space_and_type(scoped, w.space.pk, other.pk)


def test_a_member_and_another_space_reach_nothing():
    w = world("cp-member")
    elsewhere = world("cp-elsewhere")
    member = owner("cp-member")
    make_membership(member, w.space)
    local_url = reverse("machine-type-consumables", args=[w.space.pk, w.kind.pk])
    foreign_url = reverse("machine-type-consumables", args=[w.space.pk, elsewhere.kind.pk])
    missing_url = reverse("machine-type-consumables", args=[w.space.pk, elsewhere.kind.pk + 1000])

    # Decisions 593/733 reserve the base-action 403 for actors with staff standing.
    for actor in (member, owner("cp-nobody")):
        with pytest.raises(Http404) as denied:
            profiles.space_and_type(actor, w.space.pk, w.kind.pk)
        assert type(denied.value) is Http404
        actor_client = client(actor)
        denied_response = actor_client.get(local_url)
        missing = actor_client.get(missing_url)
        assert denied_response.status_code == missing.status_code == 404
        assert denied_response.json()["code"] == missing.json()["code"] == "not_found"
        assert denied_response.content == missing.content

    # Decisions 625/1069 conceal the foreign type from staff outside its reach.
    with pytest.raises(NotFound) as foreign_type:
        profiles.space_and_type(w.staff, w.space.pk, elsewhere.kind.pk)
    assert type(foreign_type.value) is NotFound
    staff = client(w.staff)
    foreign = staff.get(foreign_url)
    missing = staff.get(missing_url)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json()["code"] == missing.json()["code"] == "not_found"
    assert foreign.content == missing.content


def test_built_in_types_take_a_per_space_profile():
    w = world("cp-builtin")
    printer = MachineType.objects.get(makerspace=None, slug="3d_printer")
    space, kind = profiles.space_and_type(w.staff, w.space.pk, printer.pk, write=True)
    row = profiles.create(w.staff, space, kind, {"key": "filament", "name": "Filament", "unit": "g",
                                                 "record_by": ["staff", "adapter"]})
    second = world("cp-builtin-2")
    assert not profiles.profile(second.space, printer).exists() and row.makerspace_id == w.space.pk

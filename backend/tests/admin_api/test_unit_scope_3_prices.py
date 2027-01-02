"""unit-scope-3 r2 F6 (decision 2321): whoever may edit a thing may price it; shared things are for whole-space staff.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest

from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    ACTOR, MONEY, SPACE, forbids, limits, refused, three,
)


def test_rooms_and_materials_are_priced_by_whole_space_staff_and_the_rest_by_who_edits_it(limits, monkeypatch):
    """r2 F6, decision 2321."""
    from apps.payments.models_pricing import PriceOverride
    from apps.payments.pricing import admin_services, targets
    kinds = PriceOverride.TargetType
    target = NS(makerspace_id=7, editable=True, machine_id=None, machine_type_id=None)
    monkeypatch.setattr(targets, "_edits", lambda actor, kind, row: row.editable)
    monkeypatch.setattr(admin_services, "_lock_space", lambda space: SPACE)
    monkeypatch.setattr(admin_services, "_target", lambda actor, space, kind, target_id: target)
    write = admin_services.set_override.__wrapped__
    limits.narrow = set(targets.ACTIONS.values())
    for kind in (kinds.BOOKABLE_SPACE, kinds.CONSUMABLE_POOL):
        assert not targets.can_price(ACTOR, kind, target), kind
        assert refused(write, ACTOR, SPACE, kind, 1, "material", mode="free"), kind
    for kind in (kinds.MACHINE, kinds.INVENTORY_PRODUCT):
        assert targets.can_price(ACTOR, kind, target), kind
        target.editable = False  # not theirs to edit, so not theirs to price
        assert not targets.can_price(ACTOR, kind, target), kind
        target.editable = True
    target.machine_id = 4  # stock of one machine goes with that machine (unit-scope-wider-4b L1)
    assert targets.can_price(ACTOR, kinds.CONSUMABLE_POOL, target)
    target.editable = False
    assert not targets.can_price(ACTOR, kinds.CONSUMABLE_POOL, target)
    target.editable, target.machine_id = True, None
    limits.narrow = set()
    assert all(targets.can_price(ACTOR, kind, target) for kind in kinds)


def test_a_machine_is_priced_by_whoever_may_change_it(limits, monkeypatch):
    """unit-scope-wider-4b L1: the card asks what saving the machine asks, so the two can never disagree."""
    from apps.machines import access
    from apps.payments.pricing import targets
    machine = NS(makerspace_id=7, pk=4)
    may = []
    monkeypatch.setattr(access, "can_manage_machine", lambda actor, row: (actor, row) in may)
    limits.narrow = {targets.ACTIONS[targets.T.MACHINE]}
    assert not targets.can_price(ACTOR, targets.T.MACHINE, machine)
    may.append((ACTOR, machine))
    assert targets.can_price(ACTOR, targets.T.MACHINE, machine)


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_cannot_make_the_shared_material_free():
    from apps.machines.models import MachineConsumablePool
    from apps.payments.models_pricing import PriceOverride
    from tests.test_machine_service_workflow import machine
    world, lead, boss, unlimit = three("us3-pool", *MONEY, "charges.machines", modules=("machines", "machine_service"))
    target = machine(world.space)
    pool = MachineConsumablePool.objects.create(makerspace=world.space, material="PLA", unit="grams",
                                                initial_grams=1000, remaining_grams=500)
    url = world.url("pricing-override", target_type="consumable_pool", target_id=pool.pk)
    body = {"component": "material", "mode": "custom", "amount": "0"}
    shown = lead.get(url)
    assert shown.status_code == 200 and shown.json()["editable"] is False
    assert forbids(lead.put(url, body, format="json"))
    assert not PriceOverride.objects.filter(makerspace=world.space).exists()
    # A machine's own price goes with the right to edit the machine.
    own = world.url("pricing-override", target_type="machine", target_id=target.pk)
    priced = lead.put(own, {"component": "per_job", "mode": "custom", "amount": "2.00"}, format="json")
    assert priced.status_code == 200, priced.content
    # So does the stock bound to that machine.
    bound = MachineConsumablePool.objects.create(makerspace=world.space, machine=target, material="Resin", unit="grams",
                                                 initial_grams=100, remaining_grams=50)
    answer = lead.put(world.url("pricing-override", target_type="consumable_pool", target_id=bound.pk), body, format="json")
    assert answer.status_code == 200, answer.content
    saved = boss.put(url, body, format="json")
    assert saved.status_code == 200, saved.content
    unlimit()
    assert lead.put(url, body, format="json").status_code == 200

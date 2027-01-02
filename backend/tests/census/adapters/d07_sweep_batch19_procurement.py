"""Retained To-Buy rows and typed procurement input for D07."""


VENDORS = ("procurement-vendors", "GET")
LIST = ("to-buy-list", "GET")
CREATE = ("to-buy-list", "POST")
DETAIL = {("to-buy-detail", method) for method in ("GET", "PATCH", "DELETE")}
REFILL = ("to-buy-refill-consumable", "POST")
CASES = {VENDORS, LIST, CREATE, REFILL} | DETAIL
ITEM = "D07 buy replacement calipers"
EDIT = "D07 buy replacement gauges"
PRINT_ITEM = "D07 buy replacement nozzle"


def refill_item(world, machine):
    # 1290 sweep: use the grams consumable's own replenishment draft and retain its received purchase; backend/apps/procurement/auto_drafts.py:90-115 and services_refill.py:26-53
    from django.utils import timezone
    from apps.machines.models import MachineConsumable
    from apps.procurement.auto_drafts import draft_for_consumable
    from apps.procurement.models import ToBuyItem

    consumable = MachineConsumable.objects.create(machine=machine, measurement="grams", label="D07 compound",
                                                  remaining=5, low_threshold=10)
    item = draft_for_consumable(consumable.pk)
    assert item is not None and item.source_consumable_id == consumable.pk
    item.status = ToBuyItem.Status.RECEIVED
    item.purchaser = world.actor
    item.received_at = timezone.now()
    item.save(update_fields=["status", "purchaser", "received_at"])
    return item


def control(case, world):
    if case == VENDORS:
        # 1290 sweep: add a live vendor through procurement's audited writer; backend/apps/procurement/services_vendors.py:42-52 and views_vendors.py:63-70
        from apps.procurement.services_vendors import create_vendor

        return {}, None, None, create_vendor(world.actor, world.space, {"name": "D07 calibration supplier"})
    from apps.procurement.models import ToBuyItem

    machine = world.objects["machines.Machine"]
    if case == CREATE:
        # 1290 sweep: provide the local machine type required in the printing stream; backend/apps/procurement/views_items.py:85-115 and access.py:175-196
        return {}, {"name": ITEM, "quantity": 2, "machine_type": machine.machine_type_id}, {"kind": "printing"}, machine
    if case == REFILL:
        item = refill_item(world, machine)
        return {"pk": item.pk}, {"amount": "10"}, None, item
    # 1290 sweep: seed one unreceived item with live purchaser and creator relations for DRF's PATCH projection; backend/apps/procurement/views_items.py:148-195,236-248 and serializers.py:53-71
    from django.utils import timezone

    item = ToBuyItem.objects.create(
        makerspace=world.space, kind=ToBuyItem.Kind.HARDWARE, status=ToBuyItem.Status.ORDERED,
        name=ITEM, quantity=2, created_by=world.actor, purchaser=world.actor, ordered_at=timezone.now(),
        machine_type=machine.machine_type)
    if case == LIST:
        # 1290 sweep: exercise each admitted stream's own witness and exclude the other stream's row; backend/apps/procurement/views_items.py:66-77 and access.py:98-112
        printing = ToBuyItem.objects.create(
            makerspace=world.space, kind=ToBuyItem.Kind.PRINTING, name=PRINT_ITEM,
            quantity=1, machine_type=machine.machine_type, created_by=world.actor)
        return {}, None, {"q": "D07 buy replacement"}, (item, printing)
    world.objects["d07_batch19_tobuy"] = item
    return {"pk": item.pk}, {"name": EDIT} if case[1] == "PATCH" else None, None, item


def assert_control(case, response, witness, actions):
    # 1290 sweep: identify the actual local vendor, typed purchase or credited origin in the returned result; backend/apps/procurement/views_items.py:66-77,168-182 and views_move.py:90-102
    data = response.data
    if case == VENDORS:
        assert (witness.pk, witness.name) in {(row["id"], row["name"]) for row in data}
    elif case == LIST:
        hardware, printing = witness
        rows = {row["id"]: row["name"] for row in data}
        assert rows.get(hardware.pk) == (hardware.name if {"manage_makerspace", "edit_inventory"} & actions else None)
        assert rows.get(printing.pk) == (printing.name if {"manage_makerspace", "manage_printing"} & actions else None)
    elif case == CREATE:
        assert (data["name"], data["machine_type"], data["quantity"]) == (ITEM, witness.machine_type_id, 2)
    elif case == REFILL:
        assert (data["id"], data["source_consumable"]) == (witness.pk, witness.source_consumable_id)
        assert data["moved_to_inventory_at"] is not None
    elif case[1] != "DELETE":
        assert (data["id"], data["name"], data["purchaser_username"], data["created_by_username"]) == (
            witness.pk, EDIT if case[1] == "PATCH" else ITEM, witness.purchaser.username, witness.created_by.username)

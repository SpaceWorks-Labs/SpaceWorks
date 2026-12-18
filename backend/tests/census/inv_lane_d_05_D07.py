"""D07-INV lane D shard, part 5 (CEN-CD): the encryption-on (COMMITTED world) cases of lane D's events admin routes.

Importing never touches the database. A booking holds PII (the member's contacts), so the workshop machine replacement chain and the
event equipment plan can only be built where tenant keys exist: lane B's `committed_world` (the real encryption service mints the keys; the
product refuses key preparation inside an open transaction). They run in `test_inv_lane_d_04_D07.py`, through the SHARED generated slot
probe body with that world (`worlds()` only needs `home`, `away`, `rows` and `clients`), and are pinned under their own key
(`lane_d_committed_slots` of `inv_pins_lane_d_committed_D07.json`, written by `record` below): in pinned mode the shared rolled-back probe
never sees them (it has no keys), exactly as lane C keeps `lane_c_slots`.
"""
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

COMMITTED_ROUTES = frozenset({"admin-event-workshop-machine-replacement", "event-equipment-plan"})
PINS_FILE = Path(__file__).with_name("inv_pins_lane_d_committed_D07.json")
KEY = "lane_d_committed_slots"
SEP = "@@"
LINE = re.compile(r"^tests/census/test_inv_lane_d_0[45]_D07\.py::\w+\[(?:(?:browser|native)-)?(.*)\] (PASSED|FAILED|ERROR|XFAIL|XPASS|SKIPPED)")


def committed(operation):
    return operation.bare_name in COMMITTED_ROUTES


def pinned_ids():
    if not PINS_FILE.exists():
        return frozenset()
    return frozenset(json.loads(PINS_FILE.read_text(encoding="utf-8")).get(KEY, ()))


_PRICES = {}
SLOT_PAIRS = {(tuple(parts[:3]), parts[3]) for parts in (entry.split(SEP) for entry in pinned_ids())}


def record(logs):
    seen = {}
    for log in logs:
        for raw in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
            match = LINE.match(raw)
            if match:
                seen.setdefault(match[1], []).append(match[2])
    current = set(pinned_ids())
    for ident, outcomes in seen.items():
        if outcomes and all(outcome == "PASSED" for outcome in outcomes):
            current.add(ident)
        else:
            current.discard(ident)
    PINS_FILE.write_text(json.dumps({KEY: sorted(current)}, indent=0, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print({KEY: len(current)})


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def workshop_chain(world):
    """The chain `tests/events/test_event_workshop_machines.py` builds: a booking of machine time linked to the event, then cancelled
    (a replacement needs a rejected or cancelled booking), with the price the replacement will confirm. Writers only:
    `create_booking`, `link_machine_booking`, `cancel_booking`, `staff_price_confirmation.preview`."""
    from uuid import uuid4
    from apps.bookings import services_bookings
    from apps.bookings.models import BookableSpace
    from apps.bookings.staff_price_confirmation import preview
    from apps.events.machine_booking_links import link_machine_booking
    from apps.events.models import Event
    from apps.machines.models import Machine, MachineType
    from tests.census.adapters.d07_models import local_row
    from tests.payments.test_track3_booking_event_charging import member_with_phone

    # `world.objects` holds model ROWS only (the slot probe snapshots every value with `type(row)._base_manager`): the chain's parts are
    # stored under their own keys, the one non-row (the quoted price) in `_PRICES`.
    if "d07-workshop-booking" in world.objects:
        return {part: world.objects["d07-workshop-" + part] for part in ("event", "link", "booking", "member", "target")} | {
            "price": _PRICES[world.space.pk]}
    space, staff = world.space, world.actor
    with _admitted(world):
        space.enabled_modules = sorted(set(space.enabled_modules) | {"bookings", "machines"})
        space.enabled_features = sorted(set(space.enabled_features) | {"charges.enabled", "charges.bookings", "machines.time_booking"})
        space.save(update_fields=["enabled_modules", "enabled_features"])
        event = local_row(Event, world)
        member = member_with_phone(f"d07-wk-member-s{space.pk}", space)
        times = []
        for name in ("laser", "cnc"):
            kind = MachineType.objects.create(makerspace=space, slug=f"{name}-{uuid4().hex[:6]}", name=name)
            machine = Machine.objects.create(makerspace=space, machine_type=kind, name=f"{name} A")
            times.append(BookableSpace.objects.create(
                makerspace=space, name=f"{name} A time", kind=BookableSpace.Kind.MACHINE, machine=machine, machine_type=kind,
                approval_mode=BookableSpace.ApprovalMode.INSTANT, payment_amount="5.00"))
        booking = services_bookings.create_booking(times[0], starts_at=event.starts_at, ends_at=event.ends_at, member=member, actor=member)
        link, _replayed = link_machine_booking(staff, space, event.pk, booking_id=booking.pk)
        services_bookings.cancel_booking(booking, actor=staff)
        shown = preview(times[1], member, booking.starts_at, booking.ends_at)
    chain = {"event": event, "link": link, "booking": booking, "member": member, "target": times[1]}
    for part, row in chain.items():
        world.objects["d07-workshop-" + part] = row
    _PRICES[space.pk] = shown["price_confirmation"]
    return {**chain, "price": _PRICES[space.pk]}


def replacement_state(operation, world):
    if operation.bare_name != "admin-event-workshop-machine-replacement":
        return {}
    chain = workshop_chain(world)
    return {"event_id": chain["event"].pk, "link_id": chain["link"].pk}


def replacement_facts(operation, world):
    if operation.bare_name != "admin-event-workshop-machine-replacement":
        return {}
    chain = workshop_chain(world)
    booking = chain["booking"]
    return {"expected_booking_id": booking.pk, "space_id": chain["target"].pk, "member_id": chain["member"].pk,
            "starts_at": booking.starts_at.isoformat(), "ends_at": booking.ends_at.isoformat(), "price_confirmation": chain["price"]}


def plan_facts(operation, world):
    """A dry-run plan (nothing is created) for one registered participant and one product: the registration holds PII, which is why the
    route is built in the encryption-on world."""
    if operation.bare_name != "event-equipment-plan":
        return {}
    from uuid import uuid4
    from apps.events.models import Event
    from tests.census.adapters.d07_models import local_row
    from tests.events.checkin_helpers import register
    from tests.payments.test_track3_booking_event_charging import member_with_phone
    from tests.return_helpers import make_product
    if "d07-plan-registration" not in world.objects:
        with _admitted(world):
            event = local_row(Event, world)
            member = member_with_phone(f"d07-plan-member-s{world.space.pk}", world.space)
            registration = event.registrations.filter(member=member).first() or register(event, member)
            product = make_product(world.space, name="d07-plan-lens")
        world.objects["d07-plan-registration"], world.objects["d07-plan-product"] = registration, product
    registration, product = world.objects["d07-plan-registration"], world.objects["d07-plan-product"]
    return {"operation_id": str(uuid4()), "requested_for": "", "dry_run": True, "lines": [{"product_id": product.pk, "quantity": 1}],
            "participants": [{"registration_id": registration.pk}]}


BUILDERS = (replacement_state,)
FACTS = (replacement_facts, plan_facts)


if __name__ == "__main__":
    record(sys.argv[1:])

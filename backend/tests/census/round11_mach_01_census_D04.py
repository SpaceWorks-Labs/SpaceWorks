"""Lane MACH (decisions 1124/1136/1137): executable exact-boundary proofs for the four new time operations.

* ``services_spaces.require_no_live_bookings``  a booking that ends exactly now is finished (not live); one second later blocks
* ``machines.services._require_no_live_work``    same boundary through the machine's linked bookable space
* ``organization_hours_admin._refuse_stranding_edit``  the held-hours check reads the TENANT's local month (627): hours held in the
  local period of the call instant block the lowering; hours held in the previous local period (the instant after local midnight) do not
* ``Warranty.clean``  expiry on the purchase day is valid (inclusive); the day before is refused
"""
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
SECOND = timedelta(seconds=1)


def _booking(space, ends_at, status="confirmed"):
    from apps.bookings.models import Booking
    return Booking.objects.create(space=space, name="Ada", email="a@example.com", phone="1", status=status,
                                  starts_at=ends_at - timedelta(hours=1), ends_at=ends_at)


def _edge_proof(refuses, make_room, case, patch):
    at = case.bounds[1]
    freeze(patch, at)
    ended = _booking(make_room(), at)
    refuses(expect=False)  # ends exactly now: finished
    ended.delete()
    _booking(make_room(), at + SECOND)
    refuses(expect=True)  # one second later: live
    from apps.bookings.models import Booking
    Booking.objects.all().delete()
    _booking(make_room(), at + SECOND, status="cancelled")
    refuses(expect=False)  # a cancelled booking never blocks


def space_bookings(invoke, case, patch):
    from apps.bookings.exceptions import SpaceHasLiveBookings
    from tests.machines.test_flow_audit_mach import _bookable
    _, _, space = _bookable("d04m-" + case.name.replace("_", "-"))

    def refuses(expect):
        if expect:
            with pytest.raises(SpaceHasLiveBookings):
                invoke(space)
        else:
            invoke(space)
    _edge_proof(refuses, lambda: space, case, patch)


def machine_bookings(invoke, case, patch):
    from apps.bookings.models import BookableSpace
    from apps.machines.service_errors import MachineHasLiveWork
    from tests.machines.test_work_orders import maintained
    w = maintained("d04m-m-" + case.name.replace("_", "-"))
    machine = w.machines[0]
    room = BookableSpace.objects.create(makerspace=w.space, name="Laser time", machine=machine,
                                        machine_type=machine.machine_type)

    def refuses(expect):
        if expect:
            with pytest.raises(MachineHasLiveWork):
                invoke(machine)
        else:
            invoke(machine)
    _edge_proof(refuses, lambda: room, case, patch)


def stranding(invoke, case, patch):
    from apps.bookings.exceptions import OrganizationHoursConflict
    from apps.bookings.models_organization_hours import OrganizationHoursAllowance
    from tests.machines.test_flow_audit_mach_1136 import _bank, _held
    end = case.bounds[1]
    held_key = f"{(end - EDGE).astimezone(NY):%Y-%m}"
    for at in (end - EDGE, end):
        bank = _bank("d04m-o-" + case.name.replace("_", "-") + ("-a" if at < end else "-b"))
        _held(bank, 400, held_key)
        row = OrganizationHoursAllowance.objects.get(makerspace=bank.space, organization=bank.org)
        freeze(patch, at)
        blocked = f"{at.astimezone(NY):%Y-%m}" == held_key  # independent oracle: the local month of the call instant
        if blocked:
            with pytest.raises(OrganizationHoursConflict):
                invoke(row, bank.org, 300, None)
        else:
            invoke(row, bank.org, 300, None)


def warranty_order(invoke, case, patch):
    from django.core.exceptions import ValidationError
    from apps.warranty.models import Warranty
    day = case.date
    invoke(Warranty(purchased_on=day, warranty_expires_on=day))  # same day: inclusive
    invoke(Warranty(purchased_on=day, warranty_expires_on=day + timedelta(days=1)))
    with pytest.raises(ValidationError) as refused:
        invoke(Warranty(purchased_on=day, warranty_expires_on=day - timedelta(days=1)))
    assert "warranty_expires_on" in refused.value.message_dict


_S, _M, _H, _W = ("bookings.services_spaces", "machines.services", "bookings.organization_hours_admin", "warranty.models")
CASES = {
    key(_S, "require_no_live_bookings"): callable_case(key(_S, "require_no_live_bookings"), space_bookings),
    key(_M, "_require_no_live_work"): callable_case(key(_M, "_require_no_live_work"), machine_bookings),
    key(_H, "_refuse_stranding_edit"): callable_case(key(_H, "_refuse_stranding_edit"), stranding),
    key(_W, "Warranty.clean"): callable_case(key(_W, "Warranty.clean"), warranty_order),
}
DATABASE_CASES = set(CASES)

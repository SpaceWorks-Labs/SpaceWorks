"""Live inventory and facilities subjects for the D07 list and command controls."""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d07_sweep_batch04_bookings import new_house_booking, new_room
from tests.census.adapters.d07_sweep_batch06_events import member


MY_MAINTENANCE = ("admin-my-maintenance", "GET")
MY_JOBS = ("admin-my-repair-jobs", "GET")
SERVICE_STATE = ("admin-service-state", "GET")
FIX_SHELF = ("admin-needs-fix-shelf", "GET")
FIX_ACTION = ("admin-needs-fix-action", "POST")
REORDER_LIST = ("admin-reorder-suggestions", "GET")
REORDER_DRAFT = ("admin-reorder-draft", "POST")
RECURRING = ("admin-recurring-bookings", "POST")
IMPACT = ("admin-room-outage-impact", "GET")
SEARCH = ("admin-search", "GET")
INVENTORY = {FIX_SHELF, FIX_ACTION, REORDER_LIST, REORDER_DRAFT, SEARCH}
CASES = INVENTORY | {MY_MAINTENANCE, MY_JOBS, SERVICE_STATE, RECURRING, IMPACT}


def inventory_command(case, world):
    # 1290 sweep: use quantity stock for the aggregate shelf and an eligible product for reorder; backend/apps/admin_api/views_needs_fix.py:28-37,56-82 and backend/apps/procurement/services_drafts.py:40-64
    from apps.inventory.availability import move_available_to_needs_fix
    from tests.return_helpers import make_product

    marker = uuid4().hex
    reorder = case in {REORDER_LIST, REORDER_DRAFT}
    row = make_product(world.space, name=f"D07 stock {marker}", tracking_mode="quantity",
                       reorder_point=10 if reorder else 0, reorder_quantity=2 if reorder else 0)
    if case == FIX_SHELF:
        move_available_to_needs_fix(row, 1)
        return {}, None, {"makerspace": world.space.pk}, row
    if case == FIX_ACTION:
        return {"pk": row.pk}, {"action": "shelve", "quantity": 1}, None, row
    if case == REORDER_DRAFT:
        return {}, {"product_id": row.pk}, None, row
    if case == SEARCH:
        return {}, None, {"makerspace_id": world.space.pk, "q": marker}, row
    return {}, None, None, row


def maintenance_command(case, world):
    # 1290 sweep: seed an active machine, actual schedules and a job assigned to the control; backend/apps/maintenance/repairs/views_staff.py:54-65,98-114 and views_maintenance.py:193-210
    from django.utils import timezone
    from apps.machines.models import Machine
    from apps.maintenance.repairs import maintenance_subjects, services_issues
    from apps.maintenance.services_workflows import create_schedule
    from tests.census.adapters.d07_sweep_batch07_equipment import local_machine
    from tests.return_helpers import make_product

    if case == MY_JOBS:
        row = services_issues.open_issue(world.actor, world.space, subject_type="inventory_product",
            subject=make_product(world.space, name="D07 repair bench"), title="D07 assigned repair")
        return {}, None, None, services_issues.assign(world.actor, row, myself=True)
    machine = Machine.objects.create(makerspace=world.space, machine_type=local_machine(world).machine_type,
                                     is_active=True, name="D07 maintenance machine")
    if case == SERVICE_STATE:
        return {}, None, None, machine
    details = {"description": "D07 scheduled maintenance", "interval_days": 30,
               "next_due": timezone.localdate() + timedelta(days=3)}
    schedule = create_schedule(machine, actor=world.actor, **details)
    item_schedule = maintenance_subjects.create_schedule(world.actor, world.space, subject_type="inventory_product",
        subject=make_product(world.space, name="D07 maintained item"), **details)
    room_schedule = maintenance_subjects.create_schedule(world.actor, world.space, subject_type="bookable_space",
        subject=new_room(world), **details)
    return {}, None, None, (schedule.pk, item_schedule.pk, room_schedule.pk)


def room_command(case, world):
    # 1290 sweep: send the local room id and a real member/window, or preview a room with an affected reservation; backend/apps/bookings/views_recurrence.py:41-49 and backend/apps/maintenance/repairs/views_outage_impact.py:60-84
    from django.utils import timezone

    room = new_room(world)
    starts = (timezone.now() + timedelta(days=2)).replace(second=0, microsecond=0)
    if case == IMPACT:
        booking = new_house_booking(world, room, starts)
        return {}, None, {"room_id": room.pk}, booking
    person = member(world, "recurring")
    body = {"member_id": person.pk, "starts_at": starts.isoformat(),
            "ends_at": (starts + timedelta(hours=1)).isoformat(), "count": 2, "interval_weeks": 1}
    return {"pk": room.pk}, body, None, room


def command(case, world):
    if case in INVENTORY:
        return inventory_command(case, world)
    if case in {MY_JOBS, MY_MAINTENANCE, SERVICE_STATE}:
        return maintenance_command(case, world)
    return room_command(case, world)


def empty_projection(case, held):
    # 1290 sweep: assert actor-relative empty projections while retaining populated home witnesses; backend/apps/maintenance/repairs/views_staff.py:54-65,98-114 and views_maintenance.py:193-210
    if case == MY_JOBS:
        return {"count": 0, "results": [], "next": None, "previous": None}
    if case == MY_MAINTENANCE and not {"edit_inventory", "manage_bookings", "manage_machines"} & held:
        return {"machine_schedules": [], "schedules": []}
    if case == SERVICE_STATE and "manage_machines" not in held:
        return []  # The roster Technician has no machine links or coverage for this fresh machine.
    if case == SEARCH and "view_inventory" not in held:
        return {"results": []}
    return None


def assert_control(case, response, witness, held):
    # 1290 sweep: bind result witnesses to the precise product, job, schedule, room, booking or search hit; backend/apps/admin_api/search.py:56-63,111-116 and backend/apps/maintenance/repairs/views_outage_impact.py:70-84
    data = response.data
    if case in {FIX_SHELF, REORDER_LIST, MY_JOBS}:
        assert witness.pk in {row["id"] for row in data["results"]}
    elif case == FIX_ACTION:
        assert (data["id"], data["needs_fix_quantity"], data["available_quantity"]) == (witness.pk, 1, 9)
    elif case == REORDER_DRAFT:
        assert (data["source_product"], data["quantity"], data["status"]) == (witness.pk, 2, "requested")
    elif case == SEARCH:
        assert [(row["entity"], row["id"], row["label"]) for row in data["results"]] == [
            ("inventory", witness.pk, witness.name)]
    elif case == MY_MAINTENANCE:
        machine, item, room = witness
        assert (machine in {row["id"] for row in data["machine_schedules"]}) == ("manage_machines" in held)
        subject_ids = {row["id"] for row in data["schedules"]}
        assert (item in subject_ids, room in subject_ids) == ("edit_inventory" in held, "manage_bookings" in held)
    elif case == SERVICE_STATE:
        assert (witness.pk, witness.name, True) in {(row["subject_id"], row["name"], row["in_service"]) for row in data}
    elif case == RECURRING:
        assert [(row["occurrence"], row["status"], row["detail"]) for row in data["occurrences"]] == [
            (1, "confirmed", ""), (2, "confirmed", "")]
        assert len({row["booking_id"] for row in data["occurrences"] if row["booking_id"] is not None}) == 2
    else:
        assert data["booking_count"] == 1 and data["already_out_of_service"] is False
        assert [(row["id"], row["status"]) for row in data["bookings"]] == [(witness.pk, "confirmed")]

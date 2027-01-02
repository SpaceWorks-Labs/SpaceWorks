"""Flow audit 1.0.0 (lane MACH): state x edit breaks found in the machine flows."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines import role_scope
from apps.machines.metering import MeteringUnit
from apps.machines.models import Machine, MachineType
from apps.machines.service_consumable_pools import correct_pool, create_pool
from apps.machines.service_workflow import accept, complete, fail, start, submit
from apps.maintenance.work_orders import create_work_order, move
from tests.machines.test_work_orders import maintained
from tests.return_helpers import make_space, make_user

pytestmark = pytest.mark.django_db


def _running(slug, config, *, unit="grams", planned):
    space, actor = make_space(slug), make_user(f"{slug}-actor")
    requester = make_user(f"{slug}-requester")
    kind = MachineType.objects.create(makerspace=space, slug=f"{slug}-t", name="Metered", capability_config=config)
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="M")
    pool = create_pool(space, actor, material="PLA", initial_grams="100", machine=machine, unit=unit)
    request = submit(machine, requester, actor=actor, requester_name="R", contact_email="r@test",
                     contact_phone="1", title="Job")
    accept(request, actor)
    key = "planned_quantity" if unit != "grams" else "planned_grams"
    start(request, actor, role_scope.EXEMPT, machine_id=machine.pk, consumable_pool_id=pool.pk, **{key: planned})
    return actor, request, pool


def test_overrun_after_the_pool_was_emptied_mid_job_still_completes_and_clips_at_zero():
    actor, request, pool = _running("mach-overrun", {}, planned="40")
    correct_pool(pool, actor, quantity_delta="-60", reason="Spool written off mid job")
    pool.refresh_from_db()
    assert pool.remaining_grams == Decimal("0.00")
    complete(request, actor, actual_minutes=5, consumptions=[], actual_grams="50")  # 10 g more than held
    request.refresh_from_db()
    pool.refresh_from_db()
    assert request.status == "completed" and request.reserved_grams == 0
    assert pool.remaining_grams == Decimal("0.00")
    assert AuditLog.objects.filter(action="machine_consumable_pool.reconcile_clamped").exists()


def test_refund_after_a_restock_to_the_initial_amount_is_clipped_not_refused():
    actor, request, pool = _running("mach-refund", {}, planned="40")
    correct_pool(pool, actor, quantity_delta="40", reason="Spool refilled mid job")  # 60 -> 100 = initial
    fail(request, actor, reason="Jam", percent_complete=0, actual_minutes=1, consumptions=[], actual_grams="0")
    request.refresh_from_db()
    pool.refresh_from_db()
    assert request.status == "failed" and request.reserved_grams == 0
    assert pool.remaining_grams == pool.initial_grams == Decimal("100.00")
    assert AuditLog.objects.filter(action="machine_consumable_pool.reconcile_clamped").exists()


def test_generic_unit_overrun_on_an_emptied_pool_completes():
    actor, request, pool = _running("mach-volume", {"metering_unit": MeteringUnit.VOLUME}, unit="milliliters",
                                    planned="40")
    correct_pool(pool, actor, quantity_delta="-60", reason="Bottle spilled")
    complete(request, actor, actual_minutes=5, consumptions=[], actual_quantity="55")
    request.refresh_from_db()
    pool.refresh_from_db()
    assert request.status == "completed" and pool.remaining_grams == Decimal("0.00")


def test_cancelling_a_work_order_that_never_started_leaves_the_machine_in_its_manual_maintenance():
    w = maintained("mach-wo-cancel")
    machine = w.machines[0]
    from apps.machines.services import set_status
    set_status(machine, w.staff, "maintenance", reason="Manual hold")
    order = create_work_order(w.staff, w.space, subject_type="machine", subject=machine, title="Plan service",
                              takes_machine_down=True)
    move(w.staff, order, "cancelled")
    machine.refresh_from_db()
    assert machine.status == "maintenance"


def test_cancelling_a_started_work_order_still_returns_the_machine():
    w = maintained("mach-wo-started")
    machine = w.machines[0]
    order = create_work_order(w.staff, w.space, subject_type="machine", subject=machine, title="Service",
                              takes_machine_down=True)
    move(w.staff, order, "in_progress")
    move(w.staff, order, "on_hold")
    move(w.staff, order, "cancelled")
    machine.refresh_from_db()
    assert machine.status == "idle"


def test_warranty_cannot_expire_before_it_was_purchased():
    from tests.test_warranty import enable_modules, make_asset
    from tests.return_helpers import authenticated_client, make_member
    space = make_space("mach-warranty-order")
    enable_modules(space, "staff_admin")
    user = make_member("mach-warranty-manager", space)
    asset = make_asset(space)
    today = timezone.localdate()
    url = reverse("admin-asset-warranty", kwargs={"pk": asset.id})
    bad = authenticated_client(user).put(url, {
        "purchased_on": str(today), "warranty_expires_on": str(today - timedelta(days=10)),
        "vendor_name": "V", "vendor_contact": "v@example.com"}, format="json")
    assert bad.status_code == 400, bad.content


# --- decision 1124: typed 409 refusals ------------------------------------------------------------

def _live_booking(space, *, status="confirmed", hours_from_now=48):
    from apps.bookings.models import Booking
    start = timezone.now() + timedelta(hours=hours_from_now)
    return Booking.objects.create(space=space, name="Ada", email="a@example.com", phone="1", status=status,
                                  starts_at=start, ends_at=start + timedelta(hours=1))


def _bookable(slug):
    from apps.bookings import services
    from apps.bookings.models import BookableSpace
    from tests.account_split.sweep_g2_helpers import service_manager
    from tests.bookings.test_services import make_makerspace
    actor = service_manager()
    makerspace = make_makerspace(slug)
    makerspace.enabled_modules = sorted(set(makerspace.enabled_modules or []) | {"machines"})
    makerspace.save(update_fields=["enabled_modules"])
    space = services.create_space(makerspace=makerspace, actor=actor, name="Room", kind=BookableSpace.Kind.OTHER,
                                  description="", capacity=2, location="", is_public=False)
    return actor, makerspace, space


def test_deactivating_a_space_with_upcoming_bookings_is_a_typed_409_naming_them():
    from apps.bookings import services
    from apps.bookings.exceptions import SpaceHasLiveBookings
    actor, _, space = _bookable("mach-deact-live")
    booking = _live_booking(space)
    with pytest.raises(SpaceHasLiveBookings) as refused:
        services.deactivate_space(space, actor=actor)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "space_has_live_bookings"
    assert refused.value.detail["booking_ids"] == [booking.pk] and refused.value.detail["count"] == 1
    space.refresh_from_db()
    assert space.is_active


def test_deactivating_is_allowed_once_the_bookings_are_cancelled_or_past():
    from apps.bookings import services
    actor, _, space = _bookable("mach-deact-clear")
    _live_booking(space, status="cancelled")
    _live_booking(space, hours_from_now=-72)
    assert services.deactivate_space(space, actor=actor).is_active is False


def test_repointing_the_machine_type_of_a_space_with_upcoming_bookings_is_refused():
    from apps.bookings import services
    from apps.bookings.exceptions import SpaceHasLiveBookings
    actor, makerspace, space = _bookable("mach-repoint-live")
    kind = MachineType.objects.create(makerspace=makerspace, slug="mach-repoint", name="Laser")
    _live_booking(space)
    with pytest.raises(SpaceHasLiveBookings):
        services.update_space(space, actor=actor, machine_type=kind.pk)
    services.update_space(space, actor=actor, name="Renamed")  # unrelated edits stay allowed
    space.refresh_from_db()
    assert space.machine_type_id is None and space.name == "Renamed"


def test_repointing_the_machine_type_is_allowed_without_upcoming_bookings():
    from apps.bookings import services
    actor, makerspace, space = _bookable("mach-repoint-clear")
    kind = MachineType.objects.create(makerspace=makerspace, slug="mach-repoint-ok", name="Laser")
    assert services.update_space(space, actor=actor, machine_type=kind.pk).machine_type_id == kind.pk


def test_retiring_a_machine_with_an_upcoming_booking_is_a_typed_409():
    from apps.machines import services as machine_services
    from apps.machines.service_errors import MachineHasLiveWork
    w = maintained("mach-retire-booking")
    machine = w.machines[0]
    from apps.bookings.models import BookableSpace
    space = BookableSpace.objects.create(makerspace=w.space, name="Laser time", machine=machine,
                                         machine_type=machine.machine_type)
    booking = _live_booking(space)
    with pytest.raises(MachineHasLiveWork) as refused:
        machine_services.retire_machine(machine, w.staff)
    assert refused.value.status_code == 409 and refused.value.detail["booking_ids"] == [booking.pk]
    machine.refresh_from_db()
    assert machine.is_active


def test_retiring_a_machine_with_an_accepted_job_is_a_typed_409_and_then_succeeds_when_clear():
    from apps.machines import services as machine_services
    from apps.machines.service_errors import MachineHasLiveWork
    from tests.machines.eta_helpers import approved
    w = maintained("mach-retire-job")
    machine = w.machines[0]
    row = approved(w, 30, created=-10)
    row.assigned_machine = machine
    row.save(update_fields=["assigned_machine"])
    with pytest.raises(MachineHasLiveWork) as refused:
        machine_services.retire_machine(machine, w.staff)
    assert refused.value.detail["service_request_ids"] == [row.pk]
    row.status = "cancelled"
    row.save(update_fields=["status"])
    assert machine_services.retire_machine(machine, w.staff).is_active is False


def test_a_pool_cannot_be_corrected_above_its_initial_amount():
    from rest_framework.exceptions import ValidationError
    space, actor = make_space("mach-pool-cap"), make_user("mach-pool-cap-actor")
    pool = create_pool(space, actor, material="PLA", initial_grams="100")
    with pytest.raises(ValidationError):
        correct_pool(pool, actor, quantity_delta="1", reason="Over the original spool")


def test_revoking_access_during_a_live_session_does_not_strand_it_and_blocks_the_next_start():
    from apps.machines import access_grants as ag
    from apps.machines.access_grants_services import grant_access, revoke_access
    from apps.machines.models import MachineSession
    from apps.machines.sessions_service import stop
    from tests.machines.session_helpers import open_session, session_world
    w = session_world("mach-revoke-live")
    machine = w.machines[0]
    row = grant_access(w.staff, w.space, w.member, machine=machine)
    session = open_session(w, machine=machine, minutes_ago=20)
    revoke_access(w.staff, row, reason="Left the course")
    assert ag.can_use(w.member, machine, include_open=False)[0] is False
    stopped = stop(session, actor=w.member, reason=MachineSession.StopReason.MEMBER)
    assert stopped.ended_at is not None  # the member can always end what they started

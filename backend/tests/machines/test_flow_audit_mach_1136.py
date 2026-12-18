"""Flow audit 1.0.0 (lane MACH), decisions 1136/1137: retired writers, org-hours edits, /control/ admission, D04 boundaries."""

from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace

import pytest
from django.utils import timezone

from tests.machines.test_flow_audit_mach import _bookable, _live_booking
from tests.machines.test_work_orders import maintained
from tests.return_helpers import make_space, make_user

pytestmark = pytest.mark.django_db

T = datetime(2026, 3, 15, 12, 0, tzinfo=dt_timezone.utc)
US = timedelta(microseconds=1)


def freeze(monkeypatch, at):
    monkeypatch.setattr(timezone, "now", lambda: at)


# --- decision 1136 (1): every machine writer answers the typed 409 machine_retired -------------------------

def test_every_machine_writer_refuses_a_retired_machine_with_machine_retired():
    from apps.machines import services
    from apps.machines.models import Machine
    from apps.machines.service_errors import MachineRetired
    w = maintained("mach-retired-writers")
    machine = w.machines[0]
    Machine.objects.filter(pk=machine.pk).update(is_active=False)
    machine.refresh_from_db()
    member = make_user("mach-retired-member")
    writers = (
        lambda: services.set_status(machine, w.staff, "idle"),
        lambda: services.log_usage(machine, w.staff, 1),
        lambda: services.assign_operator(machine, w.staff, member, "operate"),
        lambda: services.remove_operator(machine, w.staff, member),
        lambda: services.log_error(machine, w.staff, "warning", "x"),
    )
    for write in writers:
        with pytest.raises(MachineRetired) as refused:
            write()
        assert refused.value.status_code == 409 and refused.value.detail["code"] == "machine_retired"


# --- decision 1136 (2): organisation hours allowance edits -----------------------------------------------

def _bank(slug, *, period="monthly", allowance=600):
    from apps.bookings.models import BookableSpace
    from apps.bookings import organization_hours_admin as service
    from apps.organizations.models import Organization, OrganizationMakerspace
    space, actor = make_space(slug), make_user(f"{slug}-actor")
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    org = Organization.objects.create(name="Org " + slug, slug="o-" + slug)
    OrganizationMakerspace.objects.create(organization=org, makerspace=space, relationship="affiliate")
    service.update_allowance(space, org, actor, allowance_minutes=allowance, period=period)
    room = BookableSpace.objects.create(makerspace=space, name="Room")
    return SimpleNamespace(space=space, actor=actor, org=org, room=room, service=service)


def _held(bank, minutes, key):
    from apps.bookings.models_organization_hours import OrganizationHoursLedger
    from apps.bookings.models import Booking
    start = timezone.now() + timedelta(days=3)
    booking = Booking.objects.create(space=bank.room, name="A", email="a@example.com", phone="1",
                                     starts_at=start, ends_at=start + timedelta(hours=1))
    OrganizationHoursLedger.objects.create(makerspace=bank.space, organization=bank.org, booking=booking,
                                           entry="consume", minutes=-minutes, period_key=key)


def test_lowering_an_allowance_below_the_held_hours_is_a_typed_409_and_allowed_above_it():
    from apps.bookings.exceptions import OrganizationHoursConflict
    bank = _bank("mach-org-lower")
    key = f"{timezone.now().astimezone(__import__('zoneinfo').ZoneInfo('America/New_York')):%Y-%m}"
    _held(bank, 400, key)
    with pytest.raises(OrganizationHoursConflict) as refused:
        bank.service.update_allowance(bank.space, bank.org, bank.actor, allowance_minutes=300)
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "organization_hours_below_held"
    assert refused.value.detail["held_minutes"] == 400 and refused.value.detail["minimum_allowance_minutes"] == 400
    assert bank.service.update_allowance(bank.space, bank.org, bank.actor, allowance_minutes=400).allowance_minutes == 400


def test_a_period_change_is_refused_while_grants_are_outstanding_under_the_old_period():
    from apps.bookings.exceptions import OrganizationHoursConflict
    bank = _bank("mach-org-period")
    bank.service.adjust(bank.space, bank.org, bank.actor, entry="grant", minutes=60, reason="Top-up")
    with pytest.raises(OrganizationHoursConflict) as refused:
        bank.service.update_allowance(bank.space, bank.org, bank.actor, period="yearly")
    assert refused.value.detail["code"] == "organization_hours_period_has_grants"
    clean = _bank("mach-org-period-clean")
    assert clean.service.update_allowance(clean.space, clean.org, clean.actor, period="yearly").period == "yearly"


# --- decision 1136 (3): a non-superadmin at the late guard cannot write in a restricted space --------------

def test_a_non_superadmin_reaching_the_late_guard_loses_the_control_bypass():
    from apps.accounts.models import User
    from apps.space_controls import superadmin_bypass as bypass
    root = User.objects.create_superuser(username="mach-bypass-root", password=None)
    plain = make_user("mach-bypass-plain")
    with bypass.scope(bypass.Bypass(label="control", phase="control")) as seen:
        bypass.confirm(plain)
        assert seen.phase == "revoked" and bypass.allows(1, "suspended") is False
    with bypass.scope(bypass.Bypass(label="control", phase="control")) as seen:
        bypass.confirm(root)
        assert seen.phase == "control" and seen.actor == root


# --- decision 1137: D04 boundary proofs (a booking ending exactly now is not live; hours bank local month) ----

def test_a_booking_that_ends_exactly_now_does_not_block_deactivating_a_space(monkeypatch):
    from apps.bookings import services
    from apps.bookings.exceptions import SpaceHasLiveBookings
    actor, _, space = _bookable("mach-d04-space")
    freeze(monkeypatch, T)
    booking = _live_booking(space, hours_from_now=0)
    type(booking).objects.filter(pk=booking.pk).update(starts_at=T - timedelta(hours=1), ends_at=T + US)
    with pytest.raises(SpaceHasLiveBookings):  # ends one microsecond after now: live
        services.deactivate_space(space, actor=actor)
    type(booking).objects.filter(pk=booking.pk).update(ends_at=T)  # ends exactly now: finished, not live
    assert services.deactivate_space(space, actor=actor).is_active is False


def test_a_booking_that_ends_exactly_now_does_not_block_retiring_a_machine(monkeypatch):
    from apps.bookings.models import BookableSpace
    from apps.machines import services
    from apps.machines.service_errors import MachineHasLiveWork
    w = maintained("mach-d04-machine")
    machine = w.machines[0]
    space = BookableSpace.objects.create(makerspace=w.space, name="Laser time", machine=machine,
                                         machine_type=machine.machine_type)
    freeze(monkeypatch, T)
    booking = _live_booking(space)
    type(booking).objects.filter(pk=booking.pk).update(starts_at=T - timedelta(hours=1), ends_at=T + US)
    with pytest.raises(MachineHasLiveWork):
        services.retire_machine(machine, w.staff)
    type(booking).objects.filter(pk=booking.pk).update(ends_at=T)
    assert services.retire_machine(machine, w.staff).is_active is False


def test_a_warranty_may_expire_on_its_purchase_day_but_not_the_day_before():
    from django.core.exceptions import ValidationError
    from apps.warranty.models import Warranty
    day = T.date()
    Warranty(purchased_on=day, warranty_expires_on=day).clean()  # same day: inclusive, valid
    with pytest.raises(ValidationError):
        Warranty(purchased_on=day, warranty_expires_on=day - timedelta(days=1)).clean()


def test_the_org_hours_period_edit_guard_follows_the_spaces_local_month(monkeypatch):
    from apps.bookings.exceptions import OrganizationHoursConflict
    bank = _bank("mach-d04-orghours")
    _held(bank, 400, "2026-03")
    last_us = datetime(2026, 4, 1, 4, 0, tzinfo=dt_timezone.utc) - US  # 23:59:59.999999 on 31 March in New York
    freeze(monkeypatch, last_us)
    with pytest.raises(OrganizationHoursConflict):
        bank.service.update_allowance(bank.space, bank.org, bank.actor, allowance_minutes=300)
    freeze(monkeypatch, datetime(2026, 4, 1, 4, 0, tzinfo=dt_timezone.utc))  # local midnight: April, nothing held
    assert bank.service.update_allowance(bank.space, bank.org, bank.actor, allowance_minutes=300).allowance_minutes == 300


def test_retiring_an_already_retired_machine_is_a_quiet_no_op():
    from apps.machines import services
    w = maintained("mach-retire-twice")
    machine = w.machines[0]
    assert services.retire_machine(machine, w.staff).is_active is False
    assert services.retire_machine(machine, w.staff).is_active is False  # no live-work check, no 409, still retired

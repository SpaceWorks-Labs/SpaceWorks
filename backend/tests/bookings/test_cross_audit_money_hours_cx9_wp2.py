"""CX9 WP2: membership allowance restoration, frozen quotes and rail-free receipts."""
from decimal import Decimal

import pytest
from django.core.cache import cache

from apps.audit.models import AuditLog
from apps.bookings.included_hours_ledger import used_minutes
from apps.bookings.models_included_hours import IncludedHoursUsage
from apps.bookings.services_bookings import approve_booking
from apps.payments.models import Payment
from apps.payments.reconciliation import mark_offline
from tests.bookings.test_included_hours_221d import book, world
from tests.payments.pricing.helpers import rate
from tests.return_helpers import settlement_details

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]


def test_membership_off_uses_no_plan_hours_and_restoration_keeps_original_usage_and_debt():
    maker, _, member, room, term, _ = world("wp2-hours-cycle", hours=3)
    first = book(room, member, day=1, hours=1)
    before = list(IncludedHoursUsage.objects.filter(booking=first).values())
    assert used_minutes(term, "booking") == 60
    modules = list(maker.enabled_modules)
    maker.enabled_modules = [key for key in modules if key != "membership"]
    maker.save(update_fields=["enabled_modules"])
    cache.clear()
    second = book(room, member, day=2, hours=2)
    charge = Payment.objects.get(subject_type="booking", subject_id=second.pk)
    assert (charge.amount, charge.currency, charge.provider, charge.status) == (Decimal("20.00"), "usd", "unclaimed", "pending")
    assert IncludedHoursUsage.objects.filter(booking=second).count() == 0
    assert list(IncludedHoursUsage.objects.filter(booking=first).values()) == before
    charge_before = Payment.objects.filter(pk=charge.pk).values().get()
    maker.enabled_modules = modules
    maker.save(update_fields=["enabled_modules"])
    cache.clear()
    third = book(room, member, day=3, hours=2)
    assert used_minutes(term, "booking") == 180
    assert IncludedHoursUsage.objects.get(booking=third).minutes == 120
    assert Payment.objects.filter(subject_type="booking", subject_id=third.pk).count() == 0
    assert list(IncludedHoursUsage.objects.filter(booking=first).values()) == before
    assert Payment.objects.filter(pk=charge.pk).values().get() == charge_before
    assert AuditLog.objects.filter(makerspace=maker, action="booking.included_hours_consumed").count() == 2


@pytest.mark.parametrize("new_rate", ["1.00", "99.00"])
def test_pending_booking_approval_uses_requested_price_despite_rate_change(new_rate):
    maker, staff, member, room, _, _ = world("wp2-frozen", hours=0, approval="approve")
    pending = book(room, member, hours=2)
    frozen = pending.pricing_snapshot
    assert (pending.status, frozen["total"]) == ("pending", "20.00")
    assert Payment.objects.filter(subject_type="booking", subject_id=pending.pk).count() == 0
    rate(maker, "bookings", per_hour=new_rate)
    approved = approve_booking(pending, actor=staff)
    charge = Payment.objects.get(subject_type="booking", subject_id=pending.pk)
    assert (approved.status, approved.pricing_snapshot) == ("confirmed", frozen)
    assert (charge.amount, charge.currency, charge.provider, charge.status) == (Decimal("20.00"), "usd", "unclaimed", "pending")
    assert AuditLog.objects.filter(makerspace=maker, action="booking.approved").count() == 1


@pytest.mark.parametrize("reason", ["empty_prices", "charges.enabled", "charges.bookings"])
def test_free_booking_creates_no_ledger_debt_or_included_hours(reason):
    maker, _, member, room, _, _ = world("wp2-free", hours=0)
    if reason == "empty_prices":
        rate(maker, "bookings", per_hour="0.00")
    else:
        maker.enabled_features = [key for key in maker.enabled_features if key != reason]
        maker.save(update_fields=["enabled_features"])
    cache.clear()
    booking = book(room, member, hours=2)
    assert booking.status == "confirmed"
    assert Payment.objects.filter(subject_type="booking", subject_id=booking.pk).count() == 0
    assert IncludedHoursUsage.objects.filter(booking=booking).count() == 0
    assert AuditLog.objects.filter(makerspace=maker, action="booking.created").count() == 1


def test_no_rail_booking_debt_settles_offline_with_one_exact_receipt():
    from apps.payments.models import ManualSettlement
    maker, _, member, room, _, _ = world("wp2-offline", hours=0)
    # Money authority is distinct from the Booking Manager's reservation authority.
    from tests.fixed_roles.helpers import staff_account
    cashier = staff_account(maker, "wp2-cashier", "space_manager")
    # _space unions requested modules with the deployment defaults.
    maker.enabled_modules = [key for key in maker.enabled_modules if key != "payments"]
    maker.save(update_fields=["enabled_modules"])
    cache.clear()
    assert "payments" not in maker.enabled_modules
    booking = book(room, member, hours=2)
    charge = Payment.objects.get(subject_type="booking", subject_id=booking.pk)
    assert (charge.amount, charge.provider, charge.status) == (Decimal("20.00"), "unclaimed", "pending")
    details = settlement_details()
    mark_offline(charge, cashier, settlement=details)
    charge.refresh_from_db()
    assert (charge.status, charge.amount, charge.provider) == ("paid_offline", Decimal("20.00"), "unclaimed")
    receipt = ManualSettlement.objects.get(payment=charge)
    assert (receipt.method, receipt.reference, receipt.received_at) == (
        details["method"], details["reference"], details["received_at"])
    assert ManualSettlement.objects.filter(payment=charge).count() == 1

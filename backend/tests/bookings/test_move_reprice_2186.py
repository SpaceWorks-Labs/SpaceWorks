"""Decision 2186: moving a booking re-prices it under the move's locks (audit backend-B20 F1, F4)."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.bookings.models import BookableSpace
from apps.bookings.services_bookings import approve_booking
from apps.bookings.services_recurrence import create_recurring_bookings
from apps.bookings.services_reschedule import reschedule_booking
from apps.bookings.services_staff_edit import edit_booking_time
from apps.payments.models import Payment
from apps.payments.pricing.errors import PriceChanged
from tests.bookings.test_included_hours_221d import book, slot, world
from tests.bookings.test_staff_price_confirmation import booking_debts

pytestmark = pytest.mark.django_db
D = Decimal


def debts(maker, booking):
    return list(booking_debts(maker).filter(subject_id=booking.pk).order_by("programme_generation"))


def confirmed(move, *args, **kwargs):
    """Run a move, read the 409 preview, then send its digest back."""
    with pytest.raises(PriceChanged) as changed:
        move(*args, **kwargs)
    digest = changed.value.detail["confirmation"]["price_confirmation"]
    return move(*args, price_confirmation=digest, **kwargs)


def _tools(maker):
    maker.enabled_features = sorted(set(maker.enabled_features) | {"bookings.staff_tools"})
    maker.save(update_fields=["enabled_features"])


def _post(member, maker, booking, start, end, **extra):
    client = APIClient()
    client.force_authenticate(member)
    url = reverse("member-booking-reschedule",
                  kwargs={"makerspace_slug": maker.slug, "public_token": booking.public_token})
    return client.post(url, {"starts_at": start.isoformat(), "ends_at": end.isoformat(), **extra}, format="json")


@pytest.mark.parametrize("hours,amount", [(4, "40.00"), (1, "10.00")])
def test_member_longer_or_shorter_move_confirms_then_replaces_the_unpaid_debt(hours, amount):
    maker, _, member, room, _, _ = world(f"rp-{hours}", hours=0)
    booking = book(room, member, hours=2)
    start, end = slot(3, hours)
    refused = _post(member, maker, booking, start, end)
    assert refused.status_code == 409 and refused.json()["code"] == "price_changed"
    assert [row.status for row in debts(maker, booking)] == ["pending"]
    digest = refused.json()["confirmation"]["price_confirmation"]
    assert _post(member, maker, booking, start, end, price_confirmation=digest).status_code == 200
    old, new = debts(maker, booking)
    assert (old.status, old.amount) == ("canceled", D("20.00"))
    assert (new.status, new.amount, new.programme_generation) == ("pending", D(amount), 1)
    assert new.pricing_snapshot["total"] == amount
    meta = AuditLog.objects.get(action="booking.rescheduled", makerspace=maker).meta
    assert (meta["old_price"], meta["new_price"], meta["money"]) == ("20.00", amount, "charge_replaced")


def test_an_unchanged_quote_changes_nothing():
    maker, _, member, room, _, _ = world("rp-same", hours=0)
    booking = book(room, member, hours=2)
    before = [row.pk for row in debts(maker, booking)]
    start, end = slot(4, 2)
    reschedule_booking(booking, actor=member, starts_at=start, ends_at=end)
    assert [row.pk for row in debts(maker, booking)] == before
    assert "money" not in AuditLog.objects.get(action="booking.rescheduled", makerspace=maker).meta


@pytest.mark.parametrize("handles", [{"status": Payment.Status.PAID_OFFLINE},
                                     {"external_order_id": "order_live", "checkout_url": "https://pay.test/x"}])
def test_member_move_of_a_paid_or_live_charge_is_refused_without_a_preview(handles):
    maker, _, member, room, _, _ = world("rp-closed", hours=0)
    booking = book(room, member, hours=1)
    Payment.objects.filter(pk=debts(maker, booking)[0].pk).update(**handles)
    start, end = slot(3, 3)
    refused = _post(member, maker, booking, start, end)
    assert refused.status_code == 409 and refused.json()["code"] == "price_changed"
    assert "confirmation" not in refused.json() and "staff" in refused.json()["detail"]
    booking.refresh_from_db()
    assert booking.ends_at - booking.starts_at == timedelta(hours=1) and len(debts(maker, booking)) == 1


def test_staff_move_of_a_paid_booking_confirms_and_never_edits_the_payment():
    maker, staff, member, room, _, _ = world("rp-staff", hours=0)
    _tools(maker)
    booking = book(room, member, hours=1)
    Payment.objects.filter(pk=debts(maker, booking)[0].pk).update(status=Payment.Status.PAID_OFFLINE)
    start, end = slot(3, 3)
    confirmed(edit_booking_time, booking, actor=staff, starts_at=start, ends_at=end)
    paid, = debts(maker, booking)
    assert (paid.status, paid.amount) == ("paid_offline", D("10.00"))
    meta = AuditLog.objects.get(action="booking.rescheduled", makerspace=maker).meta
    assert (meta["old_price"], meta["new_price"], meta["money"]) == ("10.00", "30.00", "left_for_staff")


def test_a_pending_booking_freezes_the_new_length_and_approval_charges_it():
    maker, staff, member, room, _, _ = world("rp-pending", hours=0, approval="approve")
    booking = book(room, member, hours=1)
    start, end = slot(3, 3)
    moved = confirmed(reschedule_booking, booking, actor=member, starts_at=start, ends_at=end)
    assert moved.pricing_snapshot["total"] == "30.00" and not debts(maker, booking)
    approve_booking(moved, actor=staff)
    assert debts(maker, booking)[0].amount == D("30.00")


def test_a_free_booking_that_outgrows_its_included_hours_raises_a_debt():
    maker, _, member, room, _, _ = world("rp-free", hours=2)
    booking = book(room, member, hours=2)
    assert not debts(maker, booking)
    start, end = slot(3, 5)
    confirmed(reschedule_booking, booking, actor=member, starts_at=start, ends_at=end)
    assert debts(maker, booking)[0].amount == D("30.00")


def test_a_same_length_move_out_of_the_plan_term_is_priced_again():
    maker, _, member, room, _, _ = world("rp-term", hours=2)
    BookableSpace.objects.filter(pk=room.pk).update(max_booking_advance_days=90)
    booking = book(room, member, hours=2)
    start, end = slot(40, 2)  # past the term that gave the two free hours
    confirmed(reschedule_booking, booking, actor=member, starts_at=start, ends_at=end)
    assert debts(maker, booking)[0].amount == D("20.00")


def test_moving_one_occurrence_of_a_series_leaves_the_others_charges():
    maker, staff, member, room, _, _ = world("rp-series", hours=0)
    maker.enabled_features = sorted(set(maker.enabled_features) | {"bookings.recurring", "bookings.staff_tools"})
    maker.save(update_fields=["enabled_features"])
    start, end = slot(1, 1)
    rows = create_recurring_bookings(room, actor=staff, member=member, starts_at=start, ends_at=end, count=2)
    first, second = (room.bookings.get(pk=row["booking_id"]) for row in rows)
    later, later_end = slot(3, 2)
    confirmed(edit_booking_time, first, actor=staff, starts_at=later, ends_at=later_end)
    assert debts(maker, first)[-1].amount == D("20.00")
    assert [(row.status, row.amount) for row in debts(maker, second)] == [("pending", D("10.00"))]


def test_owner_move_runs_who_can_use():
    from apps.groupings.eligibility import EligibilityRefused
    from apps.groupings.models_eligibility import EligibilityPolicy

    maker, _, member, room, _, _ = world("rp-eligible", hours=0)
    booking = book(room, member, hours=1)
    EligibilityPolicy.objects.create(makerspace=maker, area="booking", item_key=f"room:{room.pk}",
                                     rule={"audience": "staff"})
    start, end = slot(3, 1)
    with pytest.raises(EligibilityRefused):
        reschedule_booking(booking, actor=member, starts_at=start, ends_at=end)


def _linked_charge(tag, monkeypatch, closes):
    """A one-hour unpaid booking whose charge has a checkout link; `closes` is the provider's answer."""
    from apps.payments import reconciliation_rail

    maker, staff, member, room, _, _ = world(tag, hours=0)
    _tools(maker)
    booking = book(room, member, hours=1)
    old = debts(maker, booking)[0]
    Payment.objects.filter(pk=old.pk).update(
        external_order_id=f"order_{tag}", checkout_url="https://pay.test/x", online_rail=Payment.OnlineRail.CHECKOUT,
        provider=Payment.Provider.RAZORPAY)
    asked = []
    monkeypatch.setattr(reconciliation_rail, "_expire_checkout_best_effort",
                        lambda payment, **kwargs: asked.append(kwargs) or closes)
    return maker, staff, booking, old.pk, asked


@pytest.mark.parametrize("closes", [True, False])
def test_staff_move_replaces_a_linked_charge_only_when_the_provider_confirms_closure(monkeypatch, closes):
    maker, staff, booking, old_pk, asked = _linked_charge(f"rp-link-{int(closes)}", monkeypatch, closes)
    start, end = slot(3, 3)
    moved = confirmed(edit_booking_time, booking, actor=staff, starts_at=start, ends_at=end)
    rows = [(row.status, row.amount) for row in debts(maker, booking)]
    meta = AuditLog.objects.get(action="booking.rescheduled", makerspace=maker).meta
    assert asked == [{"require_remote_close": True}]
    if closes:
        assert rows == [("canceled", D("10.00")), ("pending", D("30.00"))]
        assert meta["money"] == "charge_replaced" and not hasattr(moved, "price_left_standing")
    else:
        assert rows == [("pending", D("10.00"))]
        assert meta["money"] == "left_for_staff"
        assert moved.price_left_standing == {"old_price": "10.00", "new_price": "30.00", "currency": meta["currency"]}


def test_a_payment_arriving_after_the_move_lands_on_the_replaced_charge(monkeypatch):
    """The provider closed the link, but money taken just before still arrives: the new debt is untouched."""
    from django.db import transaction

    from apps.payments.capture_flags import promote_cancelled

    maker, staff, booking, old_pk, _ = _linked_charge("rp-late", monkeypatch, True)
    start, end = slot(3, 3)
    confirmed(edit_booking_time, booking, actor=staff, starts_at=start, ends_at=end)
    with transaction.atomic():
        promote_cancelled(Payment.objects.select_related("makerspace").get(pk=old_pk),
                          provider=Payment.Provider.RAZORPAY, provider_payment_id="pay_late")
    assert [(row.status, row.amount) for row in debts(maker, booking)] == [
        ("paid_online", D("10.00")), ("pending", D("30.00"))]


def test_staff_move_leaves_a_charge_someone_is_paying_without_asking_the_provider(monkeypatch):
    maker, staff, booking, old_pk, asked = _linked_charge("rp-paying", monkeypatch, True)
    Payment.objects.filter(pk=old_pk).update(stripe_payment_intent_id="pi_live")
    start, end = slot(3, 3)
    confirmed(edit_booking_time, booking, actor=staff, starts_at=start, ends_at=end)
    assert not asked and [(row.status, row.amount) for row in debts(maker, booking)] == [("pending", D("10.00"))]


def test_a_move_refused_after_the_link_was_closed_leaves_a_payable_charge(monkeypatch):
    """Audit backend-B20-r3 F4: the retry fails, so the closed page must not stay on the charge."""
    from rest_framework.exceptions import ValidationError

    from apps.bookings import services_staff_edit
    from apps.payments import reconciliation_rail

    maker, staff, booking, old_pk, _ = _linked_charge("rp-refused", monkeypatch, True)
    closed, admit = [], services_staff_edit.validate_admission
    monkeypatch.setattr(reconciliation_rail, "_expire_checkout_best_effort",
                        lambda payment, **kwargs: closed.append(payment.pk) or True)

    def admit_until_closed(*args, **kwargs):
        if closed:
            raise ValidationError({"starts_at": "taken meanwhile"})
        return admit(*args, **kwargs)

    start, end = slot(3, 3)
    with pytest.raises(PriceChanged) as changed:
        edit_booking_time(booking, actor=staff, starts_at=start, ends_at=end)
    monkeypatch.setattr(services_staff_edit, "validate_admission", admit_until_closed)
    with pytest.raises(ValidationError):
        edit_booking_time(booking, actor=staff, starts_at=start, ends_at=end,
                          price_confirmation=changed.value.detail["confirmation"]["price_confirmation"])
    charge, = debts(maker, booking)
    assert closed == [old_pk]
    assert (charge.status, charge.amount, charge.checkout_url, charge.external_order_id) == (
        "pending", D("10.00"), "", None)
    assert AuditLog.objects.filter(action="payment.checkout_expired", makerspace=maker).count() == 1

"""Five real commands, two PostgreSQL sessions, exact winning writes and audits.

Factories run once per parameter because transaction=True flushes between cases;
sharing committed module fixtures would leave later cases referring to deleted rows.
No lock, permission, gate, quantity service or audit writer is mocked.
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.bookings import services_bookings
from apps.bookings.exceptions import BookingConflict
from apps.bookings.models import Booking
from apps.events import services as event_services
from apps.events.models import Event, EventRegistration
from apps.inventory import availability
from apps.inventory.availability_types import InsufficientStock
from apps.makerspaces.models import StorageQuotaReservation
from apps.makerspaces.storage_reservations import reserve, reserved_bytes
from apps.operations.models import InventoryAdjustment
from apps.payments.models import ManualSettlement, Payment, PaymentDocument
from apps.payments.reconciliation import PaymentConflict, reconcile_payments
from tests.bookings.test_services import make_space as make_room
from tests.events.test_services import make_event
from tests.payments.test_refunds import paid_deposit
from tests.return_helpers import make_member, make_product, make_space, settlement_details
from tests.census.races_census_D03 import Refusal, race

pytestmark = pytest.mark.django_db(transaction=True)
FAMILIES = ("last_unit", "last_seat", "last_slot", "ledger_settle", "quota_reserve")


def last_unit(space, actor):
    product = make_product(space, total_quantity=1, available_quantity=1)

    def consume(_):
        row = availability.consume_available(product, 1, "D03 last unit", actor)
        return row.available_quantity

    before = AuditLog.objects.filter(makerspace=space).count()
    results = race(consume, (InsufficientStock,), contended_row=(type(product), product.pk))
    assert results.count(0) == 1
    assert results.count(Refusal(409, "insufficient_stock")) == 1
    product.refresh_from_db()
    assert (product.available_quantity, product.total_quantity, product.reserved_quantity,
            product.issued_quantity, product.damaged_quantity, product.lost_quantity) == (0, 0, 0, 0, 0, 0)
    assert InventoryAdjustment.objects.filter(product=product).count() == 1
    assert list(InventoryAdjustment.objects.filter(product=product).values_list("delta_available", flat=True)) == [-1]
    assert AuditLog.objects.filter(makerspace=space).count() == before + 1
    assert AuditLog.objects.filter(makerspace=space, action="inventory.quantity_adjusted").count() == 1


def last_seat(space, actor):
    event = make_event(space, capacity=1)

    def register(index):
        row = event_services.register(Event.objects.get(pk=event.pk), name=f"Guest {index}",
                                      email=f"d03-{index}@example.test", phone="123")
        return row.status

    before = AuditLog.objects.filter(makerspace=space).count()
    assert sorted(race(register, contended_row=(Event, event.pk))) == ["registered", "waitlisted"]
    assert EventRegistration.objects.filter(event=event).count() == 2
    assert EventRegistration.objects.filter(event=event, status="registered").count() == 1
    assert EventRegistration.objects.filter(event=event, status="waitlisted").count() == 1
    assert AuditLog.objects.filter(makerspace=space).count() == before + 2
    assert AuditLog.objects.filter(makerspace=space, action="event.registration_created").count() == 2
    event.refresh_from_db()
    assert event.capacity == 1


def last_slot(space, actor):
    room = make_room(makerspace=space, actor=actor)
    begins = timezone.now() + timedelta(hours=2)

    def book(index):
        row = services_bookings.create_booking(room, starts_at=begins, ends_at=begins + timedelta(hours=1),
                                               name=f"Guest {index}", email=f"slot-{index}@example.test", phone="123")
        return row.status

    before = AuditLog.objects.filter(makerspace=space).count()
    results = race(book, (BookingConflict,), contended_row=(type(room), room.pk))
    assert results.count("confirmed") == 1
    assert results.count(Refusal(409, "booking_conflict")) == 1
    assert Booking.objects.filter(space=room).count() == 1
    assert Booking.objects.filter(space=room, status="confirmed").count() == 1
    # The winner's confirmation mail now records its own delivery receipt (notification.email_accepted).
    # The booking trail is still exactly one entry, the loser leaves nothing, and at most one receipt exists.
    emitted = list(AuditLog.objects.filter(makerspace=space).order_by("pk").values_list("action", flat=True)[before:])
    assert [a for a in emitted if not a.startswith("notification.")] == ["booking.created"]
    assert emitted.count("notification.email_accepted") <= 1
    assert AuditLog.objects.filter(makerspace=space, action="booking.created").count() == 1


def ledger_settle(space, actor):
    payment = paid_deposit(space, actor, status=Payment.Status.PENDING, intent="")
    # Reconcile directly: mark_offline's compatibility wrapper intentionally returns
    # an already-terminal payment without pretending a second settlement won.
    def settle(index):
        rows = reconcile_payments(actor=actor, makerspace_id=space.pk, payment_ids=[payment.pk],
                                  target_status=Payment.Status.PAID_OFFLINE,
                                  settlement=settlement_details(reference=f"D03-{index}"))
        return rows[0].status

    before = AuditLog.objects.filter(makerspace=space).count()
    results = race(settle, (PaymentConflict,), contended_row=(Payment, payment.pk))
    assert results.count("paid_offline") == 1
    assert results.count(Refusal(409, "payment_terminal")) == 1
    payment.refresh_from_db()
    assert (payment.status, payment.amount, payment.currency) == ("paid_offline", Decimal("10.00"), "usd")
    assert Payment.objects.filter(makerspace=space).count() == 1
    assert ManualSettlement.objects.filter(payment=payment).count() == 1
    receipt = ManualSettlement.objects.get(payment=payment)
    assert (receipt.amount, receipt.currency, receipt.method) == (Decimal("10.00"), "usd", "cash")
    assert PaymentDocument.objects.filter(payment=payment, kind="receipt").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="payment.paid_offline").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="payment.document_issued").count() == 1
    assert AuditLog.objects.filter(makerspace=space).count() == before + 2


def quota_reserve(space, actor):
    space.resource_limit_overrides = {"storage": 1}
    space.save(update_fields=["resource_limit_overrides"])

    def hold(index):
        key = f"items/{space.pk}/d03-{index}.png"
        row = reserve(space.pk, key, 1, bucket="evidence", staging_key=f"{key}.staging", ttl=60)
        return row.size_bytes

    before = AuditLog.objects.filter(makerspace=space).count()
    results = race(hold, (ValidationError,), contended_row=(type(space), space.pk))
    assert results.count(1) == 1
    assert results.count(Refusal(400, "limit_reached")) == 1
    assert StorageQuotaReservation.objects.filter(makerspace=space).count() == 1
    assert list(StorageQuotaReservation.objects.filter(makerspace=space).values_list(
        "size_bytes", "converted", "released")) == [(1, False, False)]
    assert reserved_bytes(space) == 1
    space.refresh_from_db()
    assert space.storage_bytes_used == 0
    # A reservation is an internal receipt; its parent presign owns the audit.
    assert AuditLog.objects.filter(makerspace=space).count() == before


@pytest.mark.parametrize("family", FAMILIES)
def test_two_connections_have_one_winner(family, settings):
    assert connection.vendor == "postgresql", "D03 requires real PostgreSQL; SQLite is not a concurrency proof"
    settings.MANAGED_PLANS_ENABLED = False
    space = make_space(f"census-d03-{family}")
    module = {"last_seat": "events", "last_slot": "bookings"}.get(family)
    if module:
        # The census must establish its own opt-in module baseline before
        # entering either worker; module-off refusals are not lock contenders.
        space.enabled_modules = sorted(set(space.enabled_modules) | {module})
        space.save(update_fields=["enabled_modules"])
    actor = make_member(f"census-d03-{family}-manager", space)
    from apps.encryption.models import PiiMakerspaceWriteFence
    PiiMakerspaceWriteFence.objects.get_or_create(makerspace_id=space.pk)
    {"last_unit": last_unit, "last_seat": last_seat, "last_slot": last_slot,
     "ledger_settle": ledger_settle, "quota_reserve": quota_reserve}[family](space, actor)

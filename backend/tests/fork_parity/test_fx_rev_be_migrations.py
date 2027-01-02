"""Exercise the release migrations against rows created with the old schema."""

from datetime import time, timedelta
from decimal import Decimal

import pytest
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from tests.account_split.test_legacy_staff_authority_migration import legacy_database, migrate

pytestmark = pytest.mark.django_db(transaction=True)

BEFORE = [("events", "0103_help_action_assignees"), ("payments", "0054_donation_pledge_idempotency")]


@pytest.fixture
def old_schema():
    with legacy_database():
        old = migrate(BEFORE)
        space = old.get_model("makerspaces", "Makerspace").objects.create(name="Upgrade", slug="rev-upgrade")
        starts = timezone.now() + timedelta(days=1)
        event = old.get_model("events", "Event").objects.create(
            title="Workshop", makerspace_id=space.pk, starts_at=starts, ends_at=starts + timedelta(hours=1),
        )
        yield old, space, event, starts


def test_event_snapshot_upgrade_backfills_existing_immutable_ledger_entries(old_schema):
    old, space, event, starts = old_schema
    entry = old.get_model("payments", "LedgerEntry").objects.create(
        makerspace_id=space.pk, event_id=event.pk, kind="expense", domain="events", category="events",
        method="cash", account="cash", amount=Decimal("20"), currency="usd", entry_date=starts.date(),
        description="Workshop supplies",
    )

    new = migrate([("payments", "0055_event_money_snapshots")])

    booked = new.get_model("payments", "LedgerEntry").objects
    assert booked.values_list("event_id_snapshot", "amount").get(pk=entry.pk) == (event.pk, Decimal("20"))
    with pytest.raises(DatabaseError, match="payments_ledgerentry rows are append-only"), transaction.atomic():
        booked.filter(pk=entry.pk).update(amount=Decimal("21"))
    with pytest.raises(DatabaseError, match="event money snapshot is immutable"), transaction.atomic():
        booked.filter(pk=entry.pk).update(event_id_snapshot=None)


def test_pending_pass_upgrade_resolves_existing_duplicates_and_preserves_collected_money(old_schema):
    old, space, event, starts = old_schema
    user = old.get_model("accounts", "User").objects.create(username="rev-upgrade-buyer")
    series = old.get_model("events", "EventSeries").objects.create(
        title="Workshop series", makerspace_id=space.pk, recurrence_timezone="UTC",
        dtstart_local_date=starts.date(), dtstart_local_time=time(10), recurrence_rule="FREQ=DAILY;COUNT=2",
        duration_minutes=60,
    )
    order_fields = dict(makerspace_id=space.pk, buyer_id=user.pk, series_id=series.pk, kind="pass",
                        currency="usd", subtotal=Decimal("30"), total=Decimal("30"))
    orders = old.get_model("events", "EventOrder").objects
    pending, keeper, paid_duplicate = [orders.create(**order_fields) for _ in range(3)]
    charges = old.get_model("payments", "Payment").objects
    charge_fields = dict(makerspace_id=space.pk, member_id=user.pk, created_by_id=user.pk,
                         subject_type="event_order", amount=Decimal("30"), currency="usd", provider="stripe")
    hosted = charges.create(subject_id=pending.pk, stripe_checkout_session_id="cs_old_pass", **charge_fields)
    first_paid = charges.create(subject_id=keeper.pk, stripe_payment_intent_id="pi_first_pass",
                                status="paid_online", **charge_fields)
    second_paid = charges.create(subject_id=paid_duplicate.pk, stripe_payment_intent_id="pi_second_pass",
                                 status="paid_online", **charge_fields)
    old.get_model("events", "EventCheckoutHold").objects.create(
        order_id=pending.pk, event_id=event.pk, makerspace_id=space.pk, seats=1, expires_at=starts,
    )

    new = migrate([("events", "0104_pending_series_pass")])

    orders = new.get_model("events", "EventOrder").objects
    assert dict(orders.filter(series_id=series.pk).values_list("pk", "status")) == {
        pending.pk: "cancelled", keeper.pk: "pending", paid_duplicate.pk: "unfulfilled",
    }
    hold = new.get_model("events", "EventCheckoutHold").objects.get(order_id=pending.pk)
    assert hold.released_at is not None and hold.release_reason == "cancelled"
    charges = new.get_model("payments", "Payment").objects
    assert charges.values_list("status", "stripe_checkout_session_id").get(pk=hosted.pk) == (
        "canceled", "cs_old_pass",
    )
    assert set(charges.filter(pk__in=(first_paid.pk, second_paid.pk)).values_list("status", flat=True)) == {
        "paid_online",
    }
    case = new.get_model("payments", "RefundCase").objects.get(payment_id=second_paid.pk)
    assert (case.status, case.reason_code, case.due_amount) == ("open", "order_unfulfilled", Decimal("30"))
    assert new.get_model("events", "EventOrderDue").objects.get(order_id=paid_duplicate.pk).refund_case_id == case.pk
    assert not new.get_model("payments", "Refund").objects.exists()
    with pytest.raises(IntegrityError) as conflict, transaction.atomic():
        orders.create(**order_fields)
    assert conflict.value.__cause__.diag.constraint_name == "event_one_pending_series_pass"

"""Paid pass admissions survive purchase switches (#183B), including recovery."""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.events.models import EventCheckoutHold, EventOrder, EventOrderSeat, EventPassType
from apps.events.orders_settlement import settle_paid_order
from apps.events.passes import place_pass_order
from apps.events.reminders_payments import missed_settlements, sweep_order_checkouts_task
from apps.makerspaces.guards import SurfaceOff
from apps.payments.models import ManualSettlement, Payment, Refund, RefundCase
from tests.events.orders_helpers import l6_space, make_staff, settle_offline, verified
from tests.events.test_series_passes import _series
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.usefixtures("events_rail")]


@pytest.mark.parametrize("key", ["events.series_passes", "events.orders", "both"])
@pytest.mark.parametrize("consumer", ["post_commit", "recovery"])
def test_paid_pass_settles_once_with_purchase_switch_independently_off(
        key, consumer, django_capture_on_commit_callbacks):
    space = l6_space("paid-pass-r18")
    staff, buyer = make_staff(space), verified("paid-pass-buyer")
    series = _series(space, staff)
    pass_type = EventPassType.objects.create(makerspace=space, series=series,
        name="Season", amount=Decimal("30"), occurrence_refund_amount=Decimal("8"))
    order, payment = place_pass_order(series, member=buyer, actor=buyer, pass_type_id=pass_type.pk)
    assert (order.status, order.total, payment.amount, payment.status, payment.provider) == (
        "pending", Decimal("30"), Decimal("30"), "pending", "unclaimed")
    occurrence_ids = list(series.occurrences.order_by("pk").values_list("pk", flat=True))
    seat_ids = list(order.seats.order_by("pk").values_list("pk", flat=True))
    assert len(occurrence_ids) == len(seat_ids) == 3
    hold = EventCheckoutHold.objects.get(order=order)
    assert (hold.seats, hold.released_at) == (3, None)
    payment_identity = (payment.pk, payment.currency, payment.subject_type, payment.subject_id)
    # Independently remove only the named switch; do not cascade away its child.
    features = list(space.enabled_features)
    removed = {"events.series_passes", "events.orders"} if key == "both" else {key}
    space.enabled_features = [feature for feature in features if feature not in removed]
    space.save(update_fields=["enabled_features"])
    assert ("events.orders" in space.enabled_features) is ("events.orders" not in removed)
    assert ("events.series_passes" in space.enabled_features) is ("events.series_passes" not in removed)

    with django_capture_on_commit_callbacks(execute=consumer == "post_commit") as callbacks:
        settle_offline(payment, staff)
    assert callbacks  # Exercise the real ledger's post-commit wiring, never a fabricated paid row.
    payment.refresh_from_db()
    assert (payment.pk, payment.currency, payment.subject_type, payment.subject_id) == payment_identity
    assert (payment.amount, payment.status, payment.provider) == (Decimal("30"), "paid_offline", "unclaimed")
    receipt = ManualSettlement.objects.get(payment=payment)
    assert (receipt.method, receipt.amount, receipt.currency, receipt.recorded_by_id) == (
        "cash", Decimal("30"), payment.currency, staff.pk)
    if consumer == "recovery":
        order.refresh_from_db()
        assert order.status == "pending"
        assert missed_settlements(50) == [order.pk]
        assert sweep_order_checkouts_task() == 1

    def assert_fulfilled():
        order.refresh_from_db()
        hold.refresh_from_db()
        payment.refresh_from_db()
        assert (order.status, order.total) == ("paid", Decimal("30"))
        assert order.paid_at is not None
        assert hold.released_at is not None and hold.release_reason == EventCheckoutHold.Reason.PAID
        assert (payment.amount, payment.status, payment.provider) == (Decimal("30"), "paid_offline", "unclaimed")
        assert list(order.seats.order_by("pk").values_list("pk", flat=True)) == seat_ids
        assert list(order.seats.order_by("event_id").values_list(
            "event_id", "status", "registration__member_id", "registration__status")) == [
                (event_id, "claimed", buyer.pk, "registered") for event_id in occurrence_ids]
        assert buyer.event_registrations.count() == 3
        assert EventOrderSeat.objects.filter(order=order, status="claimed").count() == 3
        assert AuditLog.objects.filter(makerspace=space, target_id=str(order.pk),
            action="event.order_paid").count() == 1
        assert AuditLog.objects.filter(makerspace=space, action="event.order_unfulfilled").count() == 0
        assert Payment.objects.filter(subject_type="event_order", subject_id=order.pk).count() == 1
        assert ManualSettlement.objects.filter(payment=payment).count() == 1
        assert not RefundCase.objects.filter(payment=payment).exists()
        assert not Refund.objects.filter(payment=payment).exists()

    assert_fulfilled()
    release_time = EventCheckoutHold.objects.get(order=order).released_at
    assert settle_paid_order(order.pk) is None
    assert sweep_order_checkouts_task() == 0
    assert missed_settlements(50) == []
    assert_fulfilled()
    assert EventCheckoutHold.objects.get(order=order).released_at == release_time

    # Settlement's exemption must never admit another purchase while switched off.
    with no_writes(), pytest.raises(SurfaceOff) as caught:
        place_pass_order(series, member=buyer, actor=buyer, pass_type_id=pass_type.pk)
    assert (caught.value.status_code, str(caught.value.detail["code"]),
            str(caught.value.detail["feature"])) == (404, "feature_disabled", "events.series_passes")
    assert_fulfilled()


@pytest.mark.parametrize("barrier", ["events", "inactive", "restricted", "events_inactive", "events_restricted"])
@pytest.mark.parametrize("kind", ["pass", "tickets"])
@pytest.mark.parametrize("consumer", ["post_commit", "recovery"])
@pytest.mark.parametrize("full", [False, True], ids=["claimable-seat", "refund-entitlement"])
def test_existing_paid_orders_settle_across_module_and_account_barriers(
        barrier, kind, consumer, full, django_capture_on_commit_callbacks):
    from datetime import timedelta
    from django.utils import timezone
    from rest_framework.exceptions import PermissionDenied
    from apps.events.orders_checkout import place_order
    from tests.events.orders_helpers import ticketed_event
    from tests.events.checkin_helpers import register
    from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

    space = l6_space("settlement-r20")
    buyer = verified("settlement-buyer")
    if kind == "pass":
        staff = make_staff(space)
        target = _series(space, staff)
        pass_type = EventPassType.objects.create(makerspace=space, series=target, name="Season", amount=Decimal("30"))
        def purchase():
            return place_pass_order(target, member=buyer, actor=buyer, pass_type_id=pass_type.pk)
    else:
        _, target, staff, ticket = ticketed_event(space, amount=30)
        def purchase():
            return place_order(target, member=buyer, actor=buyer,
                request={"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]})
    order, payment = purchase()
    hold = EventCheckoutHold.objects.get(order=order)
    seat_ids = list(order.seats.order_by("pk").values_list("pk", flat=True))
    assert len(seat_ids) == (3 if kind == "pass" else 1)
    identity = (payment.pk, payment.amount, payment.currency, payment.subject_type, payment.subject_id)
    assert (order.status, payment.status, hold.released_at) == ("pending", "pending", None)
    if full:
        occupant = verified("occupant")
        hold.expires_at = timezone.now() - timedelta(minutes=1)
        hold.save(update_fields=["expires_at"])
        for seat in order.seats.select_related("event"):
            event = seat.event
            event.capacity = 1
            event.save(update_fields=["capacity"])
            register(event, occupant)
    if barrier.startswith("events"):
        space.enabled_modules = [key for key in space.enabled_modules if key != "events"]
        space.save(update_fields=["enabled_modules"])
    if barrier.endswith("inactive"):
        buyer.is_active = False
        buyer.save(update_fields=["is_active"])
    elif barrier.endswith("restricted"):
        buyer.access_status = "restricted"
        buyer.save(update_fields=["access_status"])
    with django_capture_on_commit_callbacks(execute=consumer == "post_commit") as callbacks:
        settle_offline(payment, staff)
    assert callbacks
    payment.refresh_from_db()
    receipt = ManualSettlement.objects.get(payment=payment)
    receipt_row = ManualSettlement.objects.filter(pk=receipt.pk).values().get()
    assert (receipt.method, receipt.amount, receipt.currency, receipt.recorded_by_id) == (
        "cash", Decimal("30"), payment.currency, staff.pk)
    if consumer == "recovery":
        order.refresh_from_db()
        assert order.status == "pending"
        assert missed_settlements(50) == [order.pk]
        assert sweep_order_checkouts_task() == 1

    def assert_terminal():
        payment.refresh_from_db()
        order.refresh_from_db()
        hold.refresh_from_db()
        assert (payment.pk, payment.amount, payment.currency, payment.subject_type, payment.subject_id) == identity
        assert (payment.status, payment.provider) == ("paid_offline", "unclaimed")
        assert ManualSettlement.objects.filter(pk=receipt.pk).values().get() == receipt_row
        assert ManualSettlement.objects.filter(payment=payment).count() == 1
        assert hold.released_at is not None and hold.release_reason == "paid"
        assert list(order.seats.order_by("pk").values_list("pk", flat=True)) == seat_ids
        assert buyer.event_registrations.count() == 0  # Interactive admission remains enforced.
        assert Refund.objects.filter(payment=payment).count() == 0
        if full:
            assert (order.status, order.paid_at) == ("unfulfilled", None)
            assert order.closed_at is not None
            assert list(order.seats.order_by("pk").values_list("status", "registration_id")) == [
                ("void", None)] * len(seat_ids)
            case = RefundCase.objects.get(payment=payment)
            assert (case.status, case.due_amount) == ("open", Decimal("30"))
            due = order.dues.get()
            assert (due.kind, due.amount, due.refund_case_id) == ("unfulfilled", Decimal("30"), case.pk)
        else:
            assert order.status == "paid" and order.paid_at is not None
            assert list(order.seats.order_by("pk").values_list("status", "registration_id", "attendee_email")) == [
                ("unclaimed", None, buyer.email)] * len(seat_ids)
            assert all(seat.invited_at is not None and len(seat.claim_token_digest) == 64 for seat in order.seats.all())
            assert not RefundCase.objects.filter(payment=payment).exists()
            assert order.dues.count() == 0
        assert AuditLog.objects.filter(makerspace=space, target_id=str(order.pk),
            action="event.order_unfulfilled").count() == int(full)
        assert AuditLog.objects.filter(makerspace=space, target_id=str(order.pk),
            action="event.order_paid").count() == int(not full)

    assert_terminal()
    release_time = EventCheckoutHold.objects.get(order=order).released_at
    # The sweep's own progress marker moves on every run; it is not the order's data.
    def settled_state():
        return {label: row for label, row in domain_snapshot().items() if label != "events.EventProgrammeSweepCursor"}
    before_replay = settled_state()
    assert settle_paid_order(order.pk) is None
    assert sweep_order_checkouts_task() == 0
    assert missed_settlements(50) == []
    assert settled_state() == before_replay
    assert EventCheckoutHold.objects.get(order=order).released_at == release_time
    # No interactive exemption: both purchases still refuse before attempted writes.
    refusal = SurfaceOff if barrier == "events" else PermissionDenied
    with no_writes(), pytest.raises(refusal) as caught:
        purchase()
    if barrier == "events":
        assert (caught.value.status_code, str(caught.value.detail["code"]),
                str(caught.value.detail["module"])) == (404, "module_disabled", "events")
    else:
        assert (caught.value.status_code, caught.value.get_codes()) == (403, "permission_denied")
    assert settled_state() == before_replay
    assert_terminal()


@pytest.mark.parametrize("kind", ["pass", "tickets"])
@pytest.mark.parametrize("invalid", ["unpaid", "wrong_buyer", "wrong_resource"])
def test_internal_settlement_exemption_requires_existing_matching_paid_order(
        kind, invalid, django_capture_on_commit_callbacks):
    from rest_framework.exceptions import APIException
    from django.http import Http404
    from apps.events.orders_checkout import place_order
    from apps.events.orders_settlement import _settle_event
    from apps.events.passes import settle_pass_order
    from apps.hardware_requests.exceptions import workflow_exception_handler
    from tests.events.orders_helpers import ticketed_event
    from tests.events.ticketing_helpers import open_event
    from tests.modules.switch_matrix_object_helpers import response_pair
    from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

    space = l6_space("verified-settlement-r20")
    buyer = verified("verified-order-buyer")
    if kind == "pass":
        staff = make_staff(space)
        target = _series(space, staff)
        pass_type = EventPassType.objects.create(makerspace=space, series=target, name="Season", amount=Decimal("30"))
        order, payment = place_pass_order(target, member=buyer, actor=buyer, pass_type_id=pass_type.pk)
        settle = settle_pass_order
    else:
        _, target, staff, ticket = ticketed_event(space, amount=30)
        order, payment = place_order(target, member=buyer, actor=buyer,
            request={"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]})
        settle = _settle_event
    if invalid != "unpaid":
        with django_capture_on_commit_callbacks(execute=False):
            settle_offline(payment, staff)
    actor = verified("not-the-buyer") if invalid == "wrong_buyer" else buyer
    if invalid == "wrong_resource":
        target = _series(space, staff) if kind == "pass" else open_event(space)
    space.enabled_modules = [key for key in space.enabled_modules if key != "events"]
    space.save(update_fields=["enabled_modules"])
    before = domain_snapshot()
    with no_writes(), pytest.raises((APIException, Http404)) as caught:
        settle(target, actor=actor, order_id=order.pk)
    assert response_pair(workflow_exception_handler(caught.value, {})) == (404, "not_found")
    assert domain_snapshot() == before
    order.refresh_from_db()
    assert order.status == "pending"
    assert EventCheckoutHold.objects.get(order=order).released_at is None

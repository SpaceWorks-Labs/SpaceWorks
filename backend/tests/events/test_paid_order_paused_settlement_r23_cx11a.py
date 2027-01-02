"""Missed ledger callbacks recover paused orders without a webhook permit."""
from datetime import timedelta
from decimal import Decimal
import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import EventCheckoutHold, EventPassType
from apps.events.orders_checkout import place_order
from apps.events.orders_settlement import _settle_event, settle_paid_order
from apps.events.passes import place_pass_order, settle_pass_order
from apps.events.reminders_payments import missed_settlements, sweep_order_checkouts_task
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.makerspaces.models import Makerspace
from apps.payments.models import ManualSettlement, Payment, Refund, RefundCase
from apps.payments.tax.models_tax import MakerspaceTaxSettings
from apps.presence.guard import MemberPresenceRequired
from apps.space_controls.errors import SpaceSuspended
from apps.space_controls.write_policy import _permits
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_runtime import assert_write_allowed
from apps.tenant_migration.middleware import _locked_response
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.events.checkin_helpers import register
from tests.events.orders_helpers import l6_space, make_staff, settle_offline, ticketed_event, verified
from tests.events.test_series_passes import _series
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot as every_row

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.usefixtures("events_rail")]


def probe(limit):
    """Which orders the settle pass would take now, without moving its turn-taking position."""
    with transaction.atomic():
        ids = missed_settlements(limit)
        transaction.set_rollback(True)
    return ids


def domain_snapshot():
    """Every domain row but the sweeps' own position, which moves on every run."""
    rows = every_row()
    rows.pop("events.EventProgrammeSweepCursor")
    return rows


def paid_order(kind, *, full=False):
    suffix = uuid4().hex[:10]
    space = l6_space("paused-order-" + suffix)
    space.enabled_features += ["billing.tax"]
    space.save(update_fields=["enabled_features"])
    MakerspaceTaxSettings.objects.create(makerspace=space, mode="single", tax_name="VAT",
        rate_bps=1800, prices_include_tax=False)
    buyer = verified("paused-buyer-" + suffix)
    if kind == "pass":
        staff = make_staff(space)
        target = _series(space, staff)
        product = EventPassType.objects.create(makerspace=space, series=target, name="Season", amount=30)
        purchase = lambda: place_pass_order(target, member=buyer, actor=buyer, pass_type_id=product.pk)
        direct = settle_pass_order
    else:
        _, target, staff, ticket = ticketed_event(space, amount=30)
        purchase = lambda: place_order(target, member=buyer, actor=buyer,
            request={"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]})
        direct = _settle_event
    order, payment = purchase()
    hold = EventCheckoutHold.objects.get(order=order)
    seats = list(order.seats.order_by("pk").values_list("pk", "event_id"))
    assert len(seats) == (3 if kind == "pass" else 1)
    assert (order.total, payment.amount, payment.status, hold.released_at) == (
        Decimal("30"), Decimal("35.40"), "pending", None)
    if full:
        occupant = verified("paused-occupant-" + suffix)
        hold.expires_at = timezone.now() - timedelta(minutes=1)
        hold.save(update_fields=["expires_at"])
        for seat in order.seats.select_related("event"):
            seat.event.capacity = 1
            seat.event.save(update_fields=["capacity"])
            register(seat.event, occupant)
    # Settle through the real ledger and receipt writer; lose only admission.
    with patch("apps.events.orders_settlement.settle_paid_order", return_value=None) as callback:
        settle_offline(payment, staff)
    callback.assert_called_once_with(order.pk)
    order.refresh_from_db()
    payment.refresh_from_db()
    assert (order.status, payment.status) == ("pending", "paid_offline")
    receipt = ManualSettlement.objects.get(payment=payment)
    assert (receipt.method, receipt.amount, receipt.currency, receipt.recorded_by_id) == (
        "cash", Decimal("35.40"), payment.currency, staff.pk)
    assert payment.tax_snapshot["entered_amount"] == "30.00"
    assert payment.tax_snapshot["figures"]["gross"] == "35.40"
    return SimpleNamespace(space=space, buyer=buyer, order=order, payment=payment, hold=hold,
        target=target, direct=direct, purchase=purchase, seats=seats,
        ledger=Payment.objects.filter(pk=payment.pk).values().get(),
        receipt=ManualSettlement.objects.filter(pk=receipt.pk).values().get())


def suspend(world):
    world.space.lifecycle_state = Makerspace.LifecycleState.SUSPENDED
    world.space.save(update_fields=["lifecycle_state"])
    assert _permits.get() == frozenset()
    with pytest.raises(SpaceSuspended) as caught:
        assert_write_allowed(world.space.pk)
    response = _locked_response(caught.value)
    assert (response.status_code, json.loads(response.content)["code"]) == (423, "space_suspended")


def assert_terminal(world, *, full=False, paused=True):
    order, payment, hold = world.order, world.payment, world.hold
    order.refresh_from_db()
    hold.refresh_from_db()
    assert Payment.objects.filter(pk=payment.pk).values().get() == world.ledger
    assert list(ManualSettlement.objects.filter(payment=payment).values()) == [world.receipt]
    assert hold.released_at is not None and hold.release_reason == "paid"
    assert list(order.seats.order_by("pk").values_list("pk", "event_id")) == world.seats
    assert Refund.objects.filter(payment=payment).count() == 0
    if full:
        assert (order.status, order.paid_at) == ("unfulfilled", None)
        assert order.closed_at is not None
        assert list(order.seats.order_by("pk").values_list("status", "registration_id")) == [
            ("void", None)] * len(world.seats)
        case = RefundCase.objects.get(payment=payment)
        assert (case.status, case.due_amount) == ("open", Decimal("35.40"))
        due = order.dues.get()
        assert (due.kind, due.amount, due.refund_case_id) == ("unfulfilled", Decimal("35.40"), case.pk)
    else:
        assert order.status == "paid" and order.paid_at is not None
        expected = ("unclaimed", None) if paused else ("claimed", world.buyer.pk)
        assert list(order.seats.order_by("pk").values_list("status", "registration__member_id")) == [
            expected] * len(world.seats)
        assert world.buyer.event_registrations.count() == (0 if paused else len(world.seats))
        assert RefundCase.objects.filter(payment=payment).count() == 0
        assert order.dues.count() == 0
    audits = AuditLog.objects.filter(makerspace=world.space, target_id=str(order.pk))
    assert audits.filter(action="event.order_paid").count() == int(not full)
    assert audits.filter(action="event.order_unfulfilled").count() == int(full)


@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("consumer", ["direct", "installed_sweep"])
@pytest.mark.parametrize("full", [False, True], ids=["original-seats", "gross-refund"])
def test_real_paid_order_settles_suspended_without_inherited_permit(kind, consumer, full, monkeypatch):
    world = paid_order(kind, full=full)
    suspend(world)
    assert probe(1) == [world.order.pk]
    # Observe a real commit callback, when queued outbound work also resumes.
    from apps.events import services_preflight
    verify = services_preflight.require_paid_settlement
    observed = []
    def verified(*args, **kwargs):
        result = verify(*args, **kwargs)
        if kwargs.get("locked"):
            transaction.on_commit(lambda: observed.append(_permits.get()))
        return result
    monkeypatch.setattr(services_preflight, "require_paid_settlement", verified)
    if consumer == "direct":
        assert world.direct(world.target, actor=world.buyer, order_id=world.order.pk).pk == world.order.pk
    else:
        assert sweep_order_checkouts_task(limit=1) == 1
    assert observed == [frozenset()]
    assert _permits.get() == frozenset()
    assert_terminal(world, full=full)
    before = domain_snapshot()
    assert world.direct(world.target, actor=world.buyer, order_id=world.order.pk).pk == world.order.pk
    assert settle_paid_order(world.order.pk) is None
    assert sweep_order_checkouts_task(limit=1) == 0
    assert probe(1) == []
    assert domain_snapshot() == before
    assert_terminal(world, full=full)
    # The settlement context cannot escape to the buyer's next interactive command.
    with no_writes(), pytest.raises(MemberPresenceRequired) as caught:
        world.purchase()
    assert response_pair(workflow_exception_handler(caught.value, {})) == (403, "membership_required")
    assert domain_snapshot() == before


@pytest.mark.parametrize("kind", ["tickets", "pass"])
def test_one_item_recovery_page_drains_older_suspended_paid_order_then_active_work(kind):
    older, later = paid_order(kind), paid_order(kind)
    assert older.order.pk < later.order.pk
    suspend(older)
    assert probe(1) == [older.order.pk]
    assert sweep_order_checkouts_task(limit=1) == 1
    assert_terminal(older)
    later.order.refresh_from_db()
    assert later.order.status == "pending"
    assert probe(1) == [later.order.pk]
    assert sweep_order_checkouts_task(limit=1) == 1
    assert_terminal(older)
    assert_terminal(later, paused=False)
    before = domain_snapshot()
    assert sweep_order_checkouts_task(limit=1) == 0
    assert probe(1) == []
    assert domain_snapshot() == before


@pytest.mark.parametrize("kind", ["tickets", "pass"])
def test_settlement_permit_preserves_suspended_tenant_source_freeze(kind):
    world = paid_order(kind)
    suspend(world)
    now = timezone.now()
    SourceMigrationGate.objects.update_or_create(makerspace=world.space, defaults={
        "state": "quiesced", "owner_id": uuid4(), "heartbeat_at": now,
        "lease_expires_at": now + timedelta(hours=1)})
    before = domain_snapshot()
    with no_writes(), pytest.raises(SourceMigrationGateClosed) as caught:
        world.direct(world.target, actor=world.buyer, order_id=world.order.pk)
    response = _locked_response(caught.value)
    assert (response.status_code, json.loads(response.content)["code"]) == (423, "tenant_migration_quiesced")
    assert _permits.get() == frozenset()
    assert domain_snapshot() == before
    assert Payment.objects.filter(pk=world.payment.pk).values().get() == world.ledger
    world.order.refresh_from_db()
    world.hold.refresh_from_db()
    assert (world.order.status, world.hold.released_at) == ("pending", None)

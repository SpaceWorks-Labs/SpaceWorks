"""Named unclaimed seats retain one redacted invitation across paused settlement."""
import json
import re
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.mail import EmailMultiAlternatives
from django.db import connection, transaction

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.events.orders_claims import find_claim
from apps.events.orders_settlement import settle_paid_order
from apps.events.models import EventCheckoutHold, EventPassType
from apps.events.orders_checkout import place_order
from apps.events.orders_settlement import _settle_event
from apps.events.passes import place_pass_order, settle_pass_order
from apps.events.reminders_payments import missed_settlements, sweep_order_checkouts_task
from apps.integrations.delivery_sources import has_retry_content
from apps.integrations.models import EmailLog
from apps.integrations.services import retry_email_log
from apps.integrations.tasks import deliver_email_task
from apps.payments.models import ManualSettlement
from apps.payments.tax.models_tax import MakerspaceTaxSettings
from apps.space_controls.write_policy import _permits
from tests.events.orders_helpers import l6_space, make_staff, settle_offline, ticketed_event, verified
from tests.events.test_paid_order_paused_settlement_r23_cx11a import suspend, assert_terminal
from tests.events.test_series_passes import _series

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.usefixtures("events_rail")]


def named_order(kind):
    suffix = uuid4().hex[:10]
    space = l6_space("invite-r25-" + suffix)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"email"})
    space.enabled_features += ["billing.tax"]
    space.save(update_fields=["enabled_modules", "enabled_features"])
    MakerspaceTaxSettings.objects.create(makerspace=space, mode="single", tax_name="VAT",
        rate_bps=1800, prices_include_tax=False)
    buyer = verified("invite-buyer-" + suffix)
    if kind == "pass":
        staff = make_staff(space)
        target = _series(space, staff)
        product = EventPassType.objects.create(makerspace=space, series=target, name="Season", amount=30)
        order, payment = place_pass_order(target, member=buyer, actor=buyer, pass_type_id=product.pk)
        direct = settle_pass_order
    else:
        _, target, staff, ticket = ticketed_event(space, amount=30)
        order, payment = place_order(target, member=buyer, actor=buyer,
            request={"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]})
        direct = _settle_event
    return SimpleNamespace(space=space, buyer=buyer, staff=staff, target=target, direct=direct,
        order=order, payment=payment, hold=EventCheckoutHold.objects.get(order=order),
        seats=list(order.seats.order_by("pk").values_list("pk", "event_id")))


def name_somebody_else(world, address):
    """The buyer gives every place away and names one person, with the marks `assign_attendees` leaves behind.

    A place nobody was named for is the buyer's own and is filled when the order is paid.
    """
    world.order.seats.update(attendee_email="", buyer_seat=False)
    seat = world.order.seats.order_by("pk").first()
    seat.attendee_email = address
    seat.save(update_fields=["attendee_email"])
    record(world.buyer, "event.order_attendees_updated", makerspace=world.space, target=world.order,
           meta={"order_id": world.order.pk, "seats": [pk for pk, _event in world.seats]})
    return seat


@pytest.mark.parametrize("kind", ["tickets", "pass"])
@pytest.mark.parametrize("paused", [False, True], ids=["active", "suspended"])
def test_settled_named_seat_has_one_recoverable_redacted_invitation(kind, paused, monkeypatch, settings):
    sent, transports = [], []

    def transport(message, fail_silently=False):
        assert not connection.in_atomic_block
        assert _permits.get() == frozenset()
        transports.append(list(message.to))
        if "/member/ticket-claims/" in message.body:
            row = EmailLog.objects.get(makerspace=world.space, event="ticket_claim_invite")
            assert (row.status, row.text_body, row.html_body) == ("sending", "", "")
            assert AuditLog.objects.filter(makerspace=world.space, action="event.seat_invited",
                meta__seat_id=row.source_id).count() == 1
            sent.append((list(message.to), message.body))
        return 1

    # Only the external mail transport is substituted. Admission, callbacks,
    # durable dispatch, source rendering, retry and delivery claims remain real.
    monkeypatch.setattr(EmailMultiAlternatives, "send", transport)
    # Eager Celery would run the worker task inside the settling write boundary's on_commit, i.e. inside its strict
    # events admission scope. Production never does that: the full profile delivers from a worker, the free profile's
    # _enqueue defers to the tick. Queue the real task and run it as the worker would, outside any caller scope.
    queued = []
    monkeypatch.setattr(deliver_email_task, "delay", queued.append)

    def worker():
        while queued:
            deliver_email_task.apply(args=[queued.pop(0)])
    world = named_order(kind)
    address = "named-attendee@example.org"
    seat = name_somebody_else(world, address)
    before_transport = len(transports)
    assert len(world.seats) == (3 if kind == "pass" else 1)
    assert (world.order.total, world.payment.amount, world.payment.status) == (
        Decimal("30"), Decimal("35.40"), "pending")
    with transaction.atomic():
        # The real ledger callback runs only when this outer transaction commits.
        if paused:
            transaction.on_commit(lambda: suspend(world))
        settle_offline(world.payment, world.staff)
        world.payment.refresh_from_db()
        receipt = ManualSettlement.objects.get(payment=world.payment)
        assert (world.payment.status, receipt.method, receipt.amount, receipt.recorded_by_id) == (
            "paid_offline", "cash", Decimal("35.40"), world.staff.pk)
        assert world.payment.tax_snapshot["entered_amount"] == "30.00"
        assert world.payment.tax_snapshot["figures"]["gross"] == "35.40"
        world.ledger = type(world.payment).objects.filter(pk=world.payment.pk).values().get()
        world.receipt = ManualSettlement.objects.filter(pk=receipt.pk).values().get()
        assert missed_settlements(1) == [world.order.pk]
    worker()
    assert_terminal(world, paused=True)
    assert _permits.get() == frozenset()
    log = EmailLog.objects.get(makerspace=world.space, event="ticket_claim_invite")
    seat.refresh_from_db()
    assert (log.to_email, log.source_kind, log.source_id, log.recipient_id) == (
        address, "events.ticket_claim", seat.pk, None)
    assert (log.status, log.error, log.attempts) == (
        ("failed", "space_suspended", 0) if paused else ("sent", "", 1))
    assert (log.text_body, log.html_body) == ("", "")
    assert has_retry_content(log) is True
    assert seat.invited_at is not None and len(seat.claim_token_digest) == 64
    assert AuditLog.objects.filter(makerspace=world.space, action="event.seat_invited",
        meta__seat_id=seat.pk).count() == 1
    assert len(sent) == int(not paused)
    if paused:
        assert len(transports) == before_transport
    original = (log.pk, seat.claim_token_digest, seat.invited_at, seat.reminded_at)
    # Settlement/recovery replay cannot mint a second invite, even while held.
    assert world.direct(world.target, actor=world.buyer, order_id=world.order.pk).pk == world.order.pk
    assert settle_paid_order(world.order.pk) is None
    assert sweep_order_checkouts_task(limit=1) == 0 and missed_settlements(1) == []
    worker()
    if paused:
        world.space.lifecycle_state = "active"
        world.space.save(update_fields=["lifecycle_state"])
        # Rotation keeps an already-issued invitation recoverable via fallbacks.
        settings.SECRET_KEY_FALLBACKS = [settings.SECRET_KEY, *settings.SECRET_KEY_FALLBACKS]
        settings.SECRET_KEY = "r25-rotated-deployment-secret"
        assert retry_email_log(None, log).pk == log.pk
        worker()
    log.refresh_from_db()
    assert (log.status, log.error, log.attempts) == ("sent", "", 1)
    assert len(sent) == 1 and sent[0][0] == [address]
    token = re.search(r"/member/ticket-claims/([A-Za-z0-9_-]+)", sent[0][1]).group(1)
    assert find_claim(token).pk == seat.pk
    assert token not in json.dumps(log.source_metadata)
    assert (log.text_body, log.html_body) == ("", "")
    assert not AuditLog.objects.filter(makerspace=world.space, meta__icontains=token).exists()
    deliver_email_task.run(log.pk)
    assert len(sent) == 1
    seat.refresh_from_db()
    assert (log.pk, seat.claim_token_digest, seat.invited_at, seat.reminded_at) == original
    assert EmailLog.objects.filter(makerspace=world.space, event="ticket_claim_invite").count() == 1
    assert AuditLog.objects.filter(makerspace=world.space, action="event.seat_invited",
        meta__seat_id=seat.pk).count() == 1
    assert_terminal(world, paused=True)

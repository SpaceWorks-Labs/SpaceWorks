"""Only a positive rounded quote raises additional ticket-change debt."""
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events import orders_checkout
from apps.events.models import EventOrder, EventOrderLine, EventRegistration, EventTicketType
from apps.events.orders_quote import TYPE_CHANGE
from apps.payments.models import Payment, Refund, RefundCase
from apps.payments.pricing.quotes import Quote, line
from tests.census.test_events_census_D05 import events_world, paid_registration  # noqa: F401
from tests.census.test_ledger_census_D05 import CHARGE_DOMAINS, NS, pricing_space, subject, uuid4
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_payments_ledger]
BOUNDARIES = [
    ("usd", "0", "0.00"), ("usd", "0.001", "0.00"), ("usd", "0.004", "0.00"),
    ("usd", "0.005", "0.01"), ("usd", "0.010", "0.01"),
    # The ledger quote precision is capped at two places even for KWD (D05).
    ("kwd", "0", "0.00"), ("kwd", "0.001", "0.00"), ("kwd", "0.004", "0.00"),
    ("kwd", "0.005", "0.01"), ("kwd", "0.010", "0.01"),
    ("jpy", "0", "0"), ("jpy", "0.001", "0"), ("jpy", "0.400", "0"),
    ("jpy", "0.499", "0"), ("jpy", "0.500", "1"), ("jpy", "1.000", "1"),
]


@pytest.fixture
def money_world(db, ensure_global_pii_write_fence):
    """The census D05 world under a slug that fits Makerspace.slug (50 characters).

    The census fixture builds its slug from the importing module's name, and this module's name is long enough
    to overflow it at setup; the world itself is built by the same census helpers, unchanged.
    """
    space, actor = pricing_space("census-d05-tcr34-" + uuid4().hex[:10], "billing.documents")
    return NS(space=space, actor=actor, subjects={domain: subject(space, domain) for domain in CHARGE_DOMAINS})


def retained():
    return tuple(list(cls.objects.order_by("pk").values()) for cls in (
        EventRegistration, EventOrder, EventOrderLine, Payment, RefundCase, Refund, AuditLog))


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("currency,difference,payable", BOUNDARIES)
@pytest.mark.parametrize("charges", [True, False], ids=["charges-on", "charges-off"])
def test_ticket_change_rounding_boundary_keeps_identity_debt_snapshot_and_exact_audits(
        events_world, native, currency, difference, payable, charges, monkeypatch):
    world = events_world
    registration = paid_registration(world, currency)
    old = EventTicketType.objects.create(makerspace=world.space, event=world.event, name="Original", amount=10)
    registration.ticket_type = old
    registration.save(update_fields=["ticket_type"])
    ticket = EventTicketType.objects.create(makerspace=world.space, event=world.event, name="Replacement",
        amount=Decimal(10) + Decimal(difference))
    # Read the same persisted thousandths as the real price resolver.
    ticket.refresh_from_db()
    raw_difference = ticket.amount - Decimal(10)
    client = member_client(registration.member, native)
    url = reverse("member-ticket-change-type", kwargs={"makerspace_id": world.space.pk, "pk": registration.pk})
    data = {"ticket_type_id": ticket.pk}
    scheduled = []
    original = orders_checkout._schedule_checkout
    def schedule(payment):
        scheduled.append(payment.pk)
        return original(payment)
    monkeypatch.setattr(orders_checkout, "_schedule_checkout", schedule)
    for key, code in (("events", "module_disabled"), ("events.transfers", "feature_disabled")):
        switched = disable(world.space, key)
        before = retained()
        cache.clear()
        with no_writes(http=True):
            denied = client.post(url, data, format="json")
        assert response_pair(denied) == (404, code), denied.data
        assert retained() == before and scheduled == []
        restore(world.space, *switched)
    if not charges:
        world.space.refresh_from_db()
        world.space.enabled_features = [key for key in world.space.enabled_features if key != "charges.events"]
        world.space.save(update_fields=["enabled_features"])
    before = list(AuditLog.objects.order_by("pk").values_list("action", flat=True))
    original_payment = list(Payment.objects.filter(makerspace=world.space).values())
    initial_version = registration.version
    cache.clear()
    result = client.post(url, data, format="json")
    assert response_pair(result) == (200, None), result.data
    debt = Decimal(payable) if charges else Decimal(0)
    assert (result.data["status"], result.data["registration_id"]) == (
        "payment_required" if debt else "changed", registration.pk)
    registration.refresh_from_db()
    assert (registration.pk, registration.member_id, registration.status, registration.ticket_type_id,
            registration.version) == (
        world.subjects["events"][1].pk, world.subjects["events"][2].pk, "registered",
        old.pk if debt else ticket.pk, initial_version if debt else initial_version + 1)
    assert list(RefundCase.objects.values()) == [] and list(Refund.objects.values()) == []
    if debt:
        order = EventOrder.objects.get(event=world.event, kind="type_change")
        payment = Payment.objects.get(makerspace=world.space, subject_type="event_order", subject_id=order.pk)
        assert (order.buyer_id, order.source_registration_id, order.target_ticket_type_id, order.subtotal,
                order.total, order.currency, payment.amount, payment.currency, payment.status) == (
            registration.member_id, registration.pk, ticket.pk, debt, debt, currency, debt, currency, "pending")
        assert list(EventOrderLine.objects.filter(order=order).values_list(
            "kind", "ticket_type_id", "quantity", "unit_amount", "line_total")) == [
                ("type_change", ticket.pk, 1, debt, debt)]
        expected_quote = Quote(domain="events", currency=currency, mode="paid", lines=(line(
            TYPE_CHANGE, currency=currency, quantity=1, unit_amount=debt, rate_source="item",
            target={"type": "event", "id": world.event.pk, "label": world.event.title},
            detail={"from_ticket_type_id": old.pk, "ticket_type_id": ticket.pk, "difference": str(raw_difference)}),))
        assert order.pricing_snapshot == payment.pricing_snapshot == expected_quote.to_snapshot()
        assert order.digest == expected_quote.digest
        assert result.data["order"]["id"] == order.pk
        assert scheduled == [payment.pk]
        assert Payment.objects.filter(makerspace=world.space).count() == len(original_payment) + 1
        effects = ["event.order_created", "payment.created", "payment.document_issued"]
    else:
        assert result.data["order"] is None and result.data["checkout_url"] == ""
        assert list(EventOrder.objects.filter(event=world.event).values()) == []
        assert list(EventOrderLine.objects.values()) == []
        assert list(Payment.objects.filter(makerspace=world.space).values()) == original_payment
        assert scheduled == []
        effects = ["event.ticket_type_changed"]
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)) == before + effects

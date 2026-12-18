"""Orders, ticket changes and promo prices exercise the real event money functions."""
from datetime import timedelta
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.events.invites import code_digest
from apps.events.models import EventOrder, EventOrderLine, EventPromoCode, EventTicketType
from apps.events.orders_errors import OrderRefused
from apps.events.orders_quote import build_quote
from apps.events.orders_refunds import policy_share
from apps.events.orders_type_change import change_type
from apps.events.promos import redeem_promo
from apps.payments.models import MakerspacePaymentSettings, Payment, Refund, RefundCase, RefundPolicy
from apps.payments.reconciliation import mark_offline
from apps.payments.services import create_payment
from tests.census.test_ledger_census_D05 import money_world as money_world
from tests.events.orders_helpers import L6_FEATURES, settings_for

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


@pytest.fixture
def events_world(money_world):
    from apps.makerspaces.module_install import install_module
    space = money_world.space
    install_module(space, "events")
    space.refresh_from_db()
    space.enabled_features = sorted(set(space.enabled_features) | set(L6_FEATURES) | {
        "events.ticket_types", "events.promo_codes"})
    space.save(update_fields=["enabled_features"])
    event = money_world.subjects["events"][1].event
    event.registration_audience = "accounts"
    event.save(update_fields=["registration_audience"])
    settings_for(event, type_changes_allowed=True)
    money_world.event = event
    return money_world


def use_currency(world, currency):
    settings = MakerspacePaymentSettings.for_makerspace(world.space)
    settings.default_currency = currency
    settings.save()


@pytest.mark.parametrize("pricing_mode,currency,raw,expected", [
    ("fixed", "usd", "1.235", "1.24"), ("fixed", "kwd", "1.235", "1.24"), ("fixed", "jpy", "9.500", "10"),
    ("fixed", "usd", "0", "0"), ("fixed", "kwd", "0", "0"), ("fixed", "jpy", "0", "0"),
    # 1290 sweep: refuse a sub-cent USD bid; backend/apps/events/orders_quote.py:88-90
    pytest.param("pwyw", "usd", "1.235", None, id="pwyw-usd-1.235-1.24"),
    ("pwyw", "kwd", "1.235", "1.24"),
    # 1290 sweep: refuse a fractional JPY bid; backend/apps/events/orders_quote.py:88-90
    pytest.param("pwyw", "jpy", "9.500", None, id="pwyw-jpy-9.500-10"),
    ("pwyw", "usd", "0", "0"), ("pwyw", "kwd", "0", "0"), ("pwyw", "jpy", "0", "0"),
    # 1290 sweep: accept a bid at USD precision; backend/apps/events/orders_quote.py:87-94
    ("pwyw", "usd", "1.24", "1.24"),
    # 1290 sweep: accept a bid at JPY precision; backend/apps/events/orders_quote.py:87-94
    ("pwyw", "jpy", "10", "10"),
    # 1290 sweep: accept a zero bid expressed at USD precision; backend/apps/events/orders_quote.py:87-94
    ("pwyw", "usd", "0.00", "0"),
])
def test_real_order_quote_zero_and_minor_unit_rounding(events_world, currency, raw, expected, pricing_mode):
    w = events_world
    use_currency(w, currency)
    ticket = EventTicketType.objects.create(makerspace=w.space, event=w.event, name="Census ticket",
                                            amount=Decimal(raw), pricing_mode=pricing_mode)
    before = AuditLog.objects.count()
    body = {"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1, "amount": raw}]}
    # 1290 sweep: pin the typed 400 and ticket identity for over-precise bids; backend/apps/events/orders_errors.py:14,25-28
    if expected is None:
        with pytest.raises(OrderRefused) as refused:
            build_quote(w.event, None, body)
        error = refused.value
        assert (type(error), error.status_code, error.code) == (OrderRefused, 400, "invalid_amount_precision")
        assert set(error.detail) == {"detail", "code", "ticket_type_id"}
        assert (error.detail["code"], error.detail["ticket_type_id"]) == ("invalid_amount_precision", str(ticket.pk))
    else:
        priced = build_quote(w.event, None, body)
        assert (priced.quote.currency, priced.quote.total, priced.seats) == (currency, Decimal(expected), 1)
        assert [(row.gross, row.discount, row.net) for row in priced.quote.lines] == [
            (Decimal(expected), Decimal(0), Decimal(expected))]
    assert Payment.objects.filter(makerspace=w.space).count() == 0
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("currency,expected", [("usd", "2.50"), ("kwd", "2.50"), ("jpy", "3")])
def test_real_promo_redemption_rounds_and_spends_exactly_one_use(events_world, currency, expected):
    w = events_world
    use_currency(w, currency)
    promo = EventPromoCode.objects.create(makerspace=w.space, event=w.event, kind="discount", percent_off=25,
                                         code_digest=code_digest("D05-promo", "promo"), max_uses=5)
    result, saving = redeem_promo(w.event, "D05-promo", Decimal(10))
    promo.refresh_from_db()
    assert (result.pk, saving, promo.uses) == (promo.pk, Decimal(expected), 1)


def paid_registration(world, currency):
    use_currency(world, currency)
    registration = world.subjects["events"][1]
    registration.quoted_amount = Decimal(10)
    registration.save(update_fields=["quoted_amount"])
    payment = create_payment(makerspace=world.space, subject_type="event_registration", subject_id=registration.pk,
        member=registration.member, amount=Decimal(10), currency=currency, created_by=world.actor)
    mark_offline(payment, world.actor, {"method": "cash", "reference": "D05 ticket", "received_at": world.event.starts_at - timedelta(hours=1)})
    return registration


@pytest.mark.parametrize("currency", ("usd", "kwd", "jpy"))
@pytest.mark.parametrize("new_amount,result_status,debt,due", [("0", "changed", "0", "10"),
    ("4", "changed", "0", "6"), ("10", "changed", "0", "0"), ("14", "payment_required", "4", "0")])
def test_real_ticket_change_zero_partial_full_and_additional_debt(events_world, currency, new_amount,
                                                                result_status, debt, due):
    w = events_world
    registration = paid_registration(w, currency)
    ticket = EventTicketType.objects.create(makerspace=w.space, event=w.event, name="Changed ticket",
                                            amount=Decimal(new_amount))
    before = AuditLog.objects.count()
    result = change_type(registration, actor=registration.member, ticket_type_id=ticket.pk)
    assert result["status"] == result_status
    new_charges = Payment.objects.filter(makerspace=w.space, subject_type="event_order")
    assert list(new_charges.values_list("amount", "currency")) == (
        [(Decimal(debt), currency)] if Decimal(debt) else [])
    assert list(RefundCase.objects.values_list("due_amount", "status")) == (
        [(Decimal(due), "open")] if Decimal(due) else [])
    assert Refund.objects.count() == 0
    # _payment calls create_payment, which issues and audits the bill.
    expected = (["event.order_created", "payment.created", "payment.document_issued"] if Decimal(debt) else
                ["event.ticket_type_changed", "payment.refund_case_opened"] if Decimal(due) else
                ["event.ticket_type_changed"])
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[before:]) == expected
    from apps.events.orders_pricing import paid_ticket_price
    assert paid_ticket_price(registration)[0] == Decimal(10) - Decimal(due)


@pytest.mark.parametrize("currency,expected", [("usd", "4.24"), ("kwd", "4.24"), ("jpy", "4")])
def test_ticket_change_order_line_equals_its_quote_and_payment(events_world, currency, expected):
    w = events_world
    registration = paid_registration(w, currency)
    ticket = EventTicketType.objects.create(makerspace=w.space, event=w.event, name="Fractional change", amount="14.235")
    result = change_type(registration, actor=registration.member, ticket_type_id=ticket.pk)
    assert result["status"] == "payment_required"
    assert (result["order"].total, result["payment"].amount, result["payment"].currency) == (
        Decimal(expected), Decimal(expected), currency)
    line = EventOrderLine.objects.get(order=result["order"])
    assert (line.unit_amount, line.line_total) == (Decimal(expected), Decimal(expected))


def test_duplicate_pass_seats_allocate_the_entire_paid_amount(django_capture_on_commit_callbacks):
    from apps.events import services
    from apps.events.models import EventPassType
    from apps.events.passes import place_pass_order
    from tests.events.orders_helpers import l6_space, make_staff, settle_offline, verified
    from tests.events.test_series_passes import _series

    space = l6_space("d05-pass-duplicate")
    staff = make_staff(space)
    series = _series(space, staff)
    currency = MakerspacePaymentSettings.for_makerspace(space)
    currency.default_currency = "usd"
    currency.save()
    pass_type = EventPassType.objects.create(makerspace=space, series=series, name="Season", amount=Decimal("10.00"))
    buyer = verified("d05-pass-holder")
    order, payment = place_pass_order(series, member=buyer, actor=buyer, pass_type_id=pass_type.pk)
    seats = list(order.seats.select_related("event").order_by("pk"))
    assert len(seats) == 3
    for seat in seats:
        services.register(seat.event, member=buyer, actor=buyer)
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(payment, staff)
    assert list(order.seats.order_by("pk").values_list("status", flat=True)) == ["void"] * 3
    assert [order.dues.get(event=seat.event).amount for seat in seats] == [
        Decimal("3.33"), Decimal("3.33"), Decimal("3.34"),
    ]
    assert (payment.amount, payment.currency) == (Decimal("10.00"), "usd")
    assert RefundCase.objects.filter(payment=payment, status="open").exists()
    assert not Refund.objects.filter(payment=payment).exists()


def test_order_refund_policy_never_subtracts_a_differently_denominated_fee(events_world):
    w = events_world
    use_currency(w, "usd")
    order = EventOrder.objects.create(makerspace=w.space, event=w.event, buyer=w.subjects["events"][2],
        currency="jpy", total=10, subtotal=10, pricing_snapshot={})
    create_payment(makerspace=w.space, subject_type="event_order", subject_id=order.pk, member=order.buyer,
        amount=Decimal(10), currency="jpy", created_by=w.actor)
    RefundPolicy.objects.create(makerspace=w.space, area="events", cancellation_fee=Decimal(3), full_before_minutes=60)
    due, facts = policy_share(order, Decimal(10), cancelled_at=w.event.starts_at - timedelta(hours=2))
    assert due == Decimal(10)
    assert facts["band"] == "full"

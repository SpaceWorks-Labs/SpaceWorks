from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

from apps.bookings import service_payments
from apps.bookings.models import Booking
from apps.machines.models import MachineServiceRequest
from apps.makerspaces.membership_plan_types import TermKind
from apps.makerspaces.models import MembershipTerm
from apps.payments.models import Payment
from apps.payments.price_drop import find_bookings, find_jobs, find_membership
from apps.payments.pricing.build_loans import late_lines, local_days
from apps.payments.pricing.rates import Rate


def _card(*, item_rate=None):
    default = Rate(amount=Decimal("10"), source="default")
    return SimpleNamespace(
        makerspace=SimpleNamespace(timezone="America/New_York"),
        currency="USD",
        prefetch=lambda *args: None,
        default=lambda key: default,
        resolve=lambda key, targets: item_rate if item_rate is not None else default,
    )


def test_late_fee_counts_the_repeated_hour_and_preserves_the_due_instant():
    card = _card()
    due = datetime(2026, 11, 1, 5, 50, tzinfo=timezone.utc)
    during_second_fold = datetime(2026, 11, 1, 6, 10, tzinfo=timezone.utc)
    items = [(SimpleNamespace(pk=1, name="Tool"), 1)]

    assert local_days(card.makerspace, due, during_second_fold) == 1
    assert local_days(card.makerspace, during_second_fold, due) == 0
    assert local_days(card.makerspace, due, due) == 0
    assert late_lines(card, items, due_at=due, now=during_second_fold)[0].gross == Decimal("10.00")
    assert late_lines(card, items, due_at=during_second_fold, now=due) == []


def test_late_fee_uses_the_cheaper_or_free_item_rate():
    due = datetime(2026, 12, 1, tzinfo=timezone.utc)
    now = due + timedelta(hours=1)
    items = [(SimpleNamespace(pk=1, name="Tool"), 1)]
    cheaper = _card(item_rate=Rate(amount=Decimal("3"), source="override"))
    free = _card(item_rate=Rate(source="override_free"))

    line, = late_lines(cheaper, items, due_at=due, now=now)
    assert (line.gross, line.target["id"]) == (Decimal("3.00"), 1)
    assert late_lines(free, items, due_at=due, now=now) == []


def test_booking_price_drop_ignores_quotes_in_a_different_currency(monkeypatch):
    booking = SimpleNamespace(pk=1, space=SimpleNamespace(name="Room"))
    queryset = Mock()
    queryset.select_related.return_value.order_by.return_value = [booking]
    monkeypatch.setattr(Booking.objects, "filter", lambda **kwargs: queryset)
    monkeypatch.setattr(find_bookings, "settled_payments", lambda *args: {1: SimpleNamespace(currency="usd", amount=Decimal("10"))})
    monkeypatch.setattr(service_payments, "booking_quote", lambda row, **_more: SimpleNamespace(currency="EUR"))

    assert find_bookings.find_bookings(object()) == []


def test_job_price_drop_ignores_quotes_in_a_different_currency(monkeypatch):
    job = SimpleNamespace(pk=1)
    queryset = Mock()
    queryset.select_related.return_value.order_by.return_value = [job]
    monkeypatch.setattr(MachineServiceRequest.objects, "filter", lambda **kwargs: queryset)
    monkeypatch.setattr(find_jobs, "settled_payments", lambda *args: {1: SimpleNamespace(currency="usd", amount=Decimal("10"))})
    monkeypatch.setattr(find_jobs, "requote", lambda row: SimpleNamespace(currency="EUR"))

    assert find_jobs.find_jobs(object()) == []


def test_price_drop_includes_a_paid_staff_opened_upcoming_term(monkeypatch):
    start = datetime(2100, 1, 1, tzinfo=timezone.utc)
    term = SimpleNamespace(pk=1, renewed_from_id=None, admission_request_id=None, currency="usd",
                           price=Decimal("100"), kind=TermKind.NEW, starts_at=start)
    plan = SimpleNamespace(pk=2, makerspace=SimpleNamespace(timezone="UTC"), currency="usd", name="Plan", amount=Decimal("80"))
    payment = SimpleNamespace(pk=3, currency="usd", amount=Decimal("100"))
    upcoming, running = Mock(), Mock()
    upcoming.order_by.return_value = [term]
    running.order_by.return_value = []
    rows = Mock(side_effect=[upcoming, running])
    paid = Mock(return_value=payment)
    monkeypatch.setattr(MembershipTerm.objects, "filter", rows)
    monkeypatch.setattr(find_membership, "_paid", paid)
    monkeypatch.setattr(find_membership, "by_total",
                        lambda payment, item, *, before, after, charged_for:
                        (before, (before - after) * payment.amount / charged_for))

    result, = find_membership.find_membership(plan)
    paid.assert_called_once_with(plan.makerspace, Payment.SubjectType.MEMBERSHIP_TERM_START, term.pk)
    assert (result.payment.pk, result.difference) == (payment.pk, Decimal("20"))

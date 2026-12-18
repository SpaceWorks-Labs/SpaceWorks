"""Decision 1042: rental and late-fee days are counted by LOCAL wall-clock duration in the space zone.

A 3-calendar-day loan across a DST change is 71 or 73 elapsed hours; it must bill 3 days, not 4.
A partial local day (+1 microsecond) still rounds up. UTC zones are unchanged.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

from apps.hardware_requests.loan_charges_rental import raise_rental
from apps.hardware_requests.models import HardwareRequest
from apps.payments.models import PricingDefault
from apps.payments.pricing.build_loans import late_lines
from tests.payments.pricing.helpers import pricing_space, rate
from tests.return_helpers import make_accepted_request, make_product

NY, UTC = ZoneInfo("America/New_York"), ZoneInfo("UTC")
EDGE = timedelta(microseconds=1)
# Local noon, three local days apart: (zone, start, label)
CASES = (
    ("America/New_York", datetime(2026, 10, 31, 12, 0, tzinfo=NY), "fall-back"),    # 73 elapsed hours
    ("America/New_York", datetime(2026, 3, 7, 12, 0, tzinfo=NY), "spring-forward"),  # 71 elapsed hours
    ("UTC", datetime(2026, 10, 31, 12, 0, tzinfo=UTC), "utc-control"),               # 72 elapsed hours
)
# per loan 1.00 + 2.00 per day (cap 9.00): 3 days -> 7.00, 4 days -> 9.00
AMOUNT = {3: Decimal("7.00"), 4: Decimal("9.00")}


def _end(start):
    """The same local wall time three calendar days later."""
    wall = start.replace(tzinfo=None) + timedelta(days=3)
    return wall.replace(tzinfo=start.tzinfo)


def _world(slug, zone):
    space, staff = pricing_space(slug)
    space.timezone = zone
    space.save(update_fields=["timezone"])
    rate(space, "loans", rental_per_loan="1.00", rental_per_day=("2.00", {"cap": Decimal("9.00")}))
    return space, staff


def _request(space, name, issued_at, due_at):
    request = make_accepted_request(space, make_product(space, name=name), 1)
    HardwareRequest.objects.filter(pk=request.pk).update(
        issued_at=issued_at, return_due_at=due_at, status=HardwareRequest.Status.ISSUED)
    request.refresh_from_db()
    return request


@pytest.mark.django_db
@pytest.mark.parametrize("zone,start,label", CASES)
def test_rental_at_checkout_bills_local_days(zone, start, label, monkeypatch):
    monkeypatch.setattr("apps.payments.services_checkout.create_checkout_url", lambda *a, **k: "")
    space, staff = _world(f"dst-co-{label}", zone)
    end = _end(start)
    for index, (due, days) in enumerate(((end - EDGE, 3), (end, 3), (end + EDGE, 4))):
        payment = raise_rental(_request(space, f"co-{index}", start, due), staff, at="checkout")
        assert payment.amount == AMOUNT[days], (label, index, payment.amount)


@pytest.mark.django_db
@pytest.mark.parametrize("zone,start,label", CASES)
def test_rental_at_return_bills_local_days(zone, start, label, monkeypatch):
    monkeypatch.setattr("apps.payments.services_checkout.create_checkout_url", lambda *a, **k: "")
    space, staff = _world(f"dst-ret-{label}", zone)
    PricingDefault.objects.filter(makerspace=space, domain="loans").update(rental_timing="at_return")
    end = _end(start)
    for index, (now, days) in enumerate(((end - EDGE, 3), (end, 3), (end + EDGE, 4))):
        request = _request(space, f"ret-{index}", start, start + timedelta(days=1))
        assert raise_rental(request, staff, at="checkout") is None  # records the deferral
        payment = raise_rental(request, staff, at="return", now=now)
        assert payment.amount == AMOUNT[days], (label, index, payment.amount)


@pytest.mark.parametrize("zone,start,label", CASES)
def test_late_fee_counts_local_days(zone, start, label):
    card = NS(makerspace=NS(timezone=zone), currency="USD", prefetch=lambda *a: None,
              default=lambda name: NS(amount=Decimal("1"), grace=0, source="default", cap=None),
              resolve=lambda name, targets: NS(amount=Decimal("1"), source="default", cap=None))
    end = _end(start)
    for now, days in ((end - EDGE, 3), (end, 3), (end + EDGE, 4)):
        found = late_lines(card, [(NS(pk=1, name="p"), 1)], due_at=start, now=now)
        assert found[0].quantity == Decimal(days), (label, now)


def test_late_grace_days_are_local_days_too():
    zone = "America/New_York"
    card = NS(makerspace=NS(timezone=zone), currency="USD", prefetch=lambda *a: None,
              default=lambda name: NS(amount=Decimal("1"), grace=3, source="default", cap=None),
              resolve=lambda name, targets: NS(amount=Decimal("1"), source="default", cap=None))
    start = datetime(2026, 10, 31, 12, 0, tzinfo=NY)
    deadline = _end(start)  # three local grace days, 73 elapsed hours
    assert late_lines(card, [(NS(pk=1, name="p"), 1)], due_at=start, now=deadline) == []
    assert late_lines(card, [(NS(pk=1, name="p"), 1)], due_at=start, now=deadline + EDGE)[0].quantity == Decimal(1)

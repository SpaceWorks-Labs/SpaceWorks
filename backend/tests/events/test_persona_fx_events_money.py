"""Persona-events lane F3/F4/F7/F14: pass attribution, seat holds without a rail, pay window, provenance."""

from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from apps.events.registration_provenance import came_via
from apps.payments.event_pass_attribution import attribute_pass_rows, split_evenly
from apps.payments.finance_rows import MoneyRow


def test_split_evenly_puts_the_remainder_cents_on_the_first_share():
    shares = split_evenly(Decimal("100.00"), "eur", 3)
    assert shares == [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")]
    assert sum(shares) == Decimal("100.00")


def test_split_evenly_zero_decimal_currency_and_empty():
    assert split_evenly(Decimal("10"), "jpy", 4) == [Decimal("4"), Decimal("2"), Decimal("2"), Decimal("2")]
    assert split_evenly(Decimal("5.00"), "eur", 0) == []


def _row(**kw):
    base = dict(at=None, column="income", domain="events", currency="eur", amount=Decimal("40.00"),
                subject_type="event_order", subject_id=7, event_id=None)
    return MoneyRow(**{**base, **kw})


def test_pass_row_is_split_over_its_occurrences_and_other_rows_pass_through():
    plain = _row(subject_id=8, event_id=5)
    with mock.patch("apps.payments.event_pass_attribution.pass_occurrences", return_value={7: [11, 12, 13, 14]}):
        out = list(attribute_pass_rows(SimpleNamespace(), [_row(), plain]))
    assert [(r.event_id, r.amount) for r in out[:4]] == [(11, Decimal("10.00")), (12, Decimal("10.00")),
                                                          (13, Decimal("10.00")), (14, Decimal("10.00"))]
    assert out[4] is plain


def test_a_pass_of_another_space_attributes_nowhere():
    row = _row()
    with mock.patch("apps.payments.event_pass_attribution.pass_occurrences", return_value={}):
        assert list(attribute_pass_rows(SimpleNamespace(), [row])) == [row]


def test_came_via_shows_the_partner_only():
    own = SimpleNamespace(registered_via_makerspace_id=1, event=SimpleNamespace(makerspace_id=1),
                          registered_via_makerspace=SimpleNamespace(name="Host"))
    partner = SimpleNamespace(registered_via_makerspace_id=2, event=SimpleNamespace(makerspace_id=1),
                              registered_via_makerspace=SimpleNamespace(name="Partner Lab"))
    none = SimpleNamespace(registered_via_makerspace_id=None, event=SimpleNamespace(makerspace_id=1))
    assert came_via(own) is None and came_via(none) is None
    assert came_via(partner) == "Partner Lab"


def test_direct_paid_registration_sites_open_the_pay_window():
    """F3 wiring: both direct-registration charge sites hand the new charge to `pay_window.open_for`."""
    import inspect
    from apps.events import services_registration_admission as admission, services_registration_helpers as helpers
    assert "pay_window.open_for(registration, create_for_registered_registration(registration, actor), actor)" in \
        inspect.getsource(helpers)
    assert "pay_window.open_for(row, create_for_registered_registration(row, actor), actor)" in \
        inspect.getsource(admission)

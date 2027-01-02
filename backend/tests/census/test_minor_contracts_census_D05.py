"""Integer minor-unit exceptions keep exact FX and never add unlike currencies."""
from uuid import UUID

import pytest

from apps.event_reimbursements.calculations import convert_minor
from apps.payments.event_payouts.ledger_math import Entry, effective_paid
from apps.payments.event_payouts.validation import PayoutValidationError

pytestmark = pytest.mark.area_payments_ledger


@pytest.mark.parametrize("currency,exponent,expected", [("USD", 2, 150), ("KWD", 3, 1500), ("JPY", 0, 2)])
def test_explicit_fx_uses_iso_minor_units_and_half_up(currency, exponent, expected):
    assert convert_minor(original_minor=1, rate="1.5", source_exponent=0, target_exponent=exponent) == expected
    assert convert_minor(original_minor=1, rate="1", source_exponent=exponent, target_exponent=exponent) == 1
    with pytest.raises(PayoutValidationError) as refused:
        convert_minor(original_minor=0, rate="1", source_exponent=exponent, target_exponent=exponent)
    assert refused.value.code == "invalid_minor_amount"


@pytest.mark.parametrize("currency,factor", [("USD", 100), ("KWD", 1000), ("JPY", 1)])
def test_payout_zero_partial_full_over_and_mixed_currencies(currency, factor):
    obligation = UUID(int=1)
    def entry(pk, amount, code=currency):
        return Entry(id=UUID(int=pk), obligation_id=obligation, chain_uuid=UUID(int=pk + 10),
                     currency=code, amount_minor=amount)
    approved = 10 * factor
    assert effective_paid([], obligation_id=obligation, currency=currency, approved_minor=0) == 0
    first, last = entry(2, 4 * factor), entry(3, 6 * factor)
    assert effective_paid([first], obligation_id=obligation, currency=currency, approved_minor=approved) == 4 * factor
    assert effective_paid([first, last], obligation_id=obligation, currency=currency, approved_minor=approved) == approved
    with pytest.raises(PayoutValidationError) as refused:
        effective_paid([first, last, entry(4, 1)], obligation_id=obligation, currency=currency, approved_minor=approved)
    assert refused.value.code == "payout_exceeds_approval"
    other = "JPY" if currency != "JPY" else "KWD"
    with pytest.raises(PayoutValidationError) as refused:
        effective_paid([first, entry(5, 1, other)], obligation_id=obligation, currency=currency, approved_minor=approved)
    assert refused.value.code == "payout_scope_mismatch"

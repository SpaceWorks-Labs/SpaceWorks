"""Execute every discovered shared rounding wrapper against literal contracts."""
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

import pytest

from tests.census.adapters.d05_money import CASES, CONTRACTS, discovered_quantizers, quantizer

pytestmark = pytest.mark.area_payments_ledger
OPERATIONS = discovered_quantizers()


def test_shared_quantizer_contracts_match_discovery():
    assert set(OPERATIONS) == set(CONTRACTS)
    assert set(CONTRACTS.values()) == {"iso", "charge", "floor"}


@pytest.mark.parametrize("operation", sorted(OPERATIONS))
@pytest.mark.parametrize("currency,raw,iso,charge,floor", CASES)
def test_shared_quantizers_obey_literal_currency_and_rounding_contracts(operation, currency, raw, iso, charge, floor):
    expected = {"iso": iso, "charge": charge, "floor": floor}[CONTRACTS[operation]]
    # A caller's ambient HALF_EVEN must not override explicit product rounding.
    with localcontext() as context:
        context.rounding = ROUND_HALF_EVEN
        result = quantizer(operation)(Decimal(raw), currency)
    assert isinstance(result, Decimal)
    assert result == Decimal(expected)

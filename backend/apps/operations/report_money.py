"""Currency precision for analytical values, independent of provider charge grids."""
from decimal import Decimal

from apps.payments.money import minor_unit_exponent, to_minor_units


def quantize_report_money(amount, currency):
    """Use the shared ISO minor-unit conversion and its explicit HALF_UP rounding.

    An average or stock valuation can retain KWD fils even when a payment rail
    captures only multiples of ten fils. No ledger amount is changed here.
    """
    return Decimal(to_minor_units(amount, currency)).scaleb(-minor_unit_exponent(currency))

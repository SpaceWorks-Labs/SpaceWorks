"""Reusable two-argument quantizer adapter; product functions remain unpatched.

Contracts distinguish observed ISO values from capturable charges (260/261)
and refund floors (R10). New source operations still require an explicit join.
"""
from importlib import import_module

from tests.census.source_census_D05 import calculators


CONTRACTS = {
    "operations/report_money.py:quantize_report_money": "iso",
    "payments/refund_policy.py:round_down": "floor",
    "payments/tax/engine.py:q": "charge",
}

# Literal expectations: do not derive the oracle with another money helper.
# currency, input, ISO HALF_UP, charge HALF_UP, refund ROUND_DOWN
CASES = (
    ("usd", "0", "0", "0", "0"),
    ("kwd", "0", "0", "0", "0"),
    ("jpy", "0", "0", "0", "0"),
    ("usd", "1.225", "1.23", "1.23", "1.22"),
    ("kwd", "1.2345", "1.235", "1.23", "1.23"),
    ("kwd", "1.235", "1.235", "1.24", "1.23"),
    ("jpy", "2.5", "3", "3", "2"),
    ("usd", "-1.225", "-1.23", "-1.23", "-1.22"),
    ("kwd", "-1.235", "-1.235", "-1.24", "-1.23"),
    ("jpy", "-2.5", "-3", "-3", "-2"),
)


def discovered_quantizers():
    """Select compatible helper names from the independent AST inventory."""
    names = {key.partition(":")[2] for key in CONTRACTS}
    return {key: fn for key, fn in calculators().items() if fn.name in names}


def quantizer(operation):
    """Resolve the source-discovered callable rather than a test replacement."""
    fn = discovered_quantizers()[operation]
    module = import_module("apps." + fn.path.removesuffix(".py").replace("/", "."))
    return getattr(module, fn.name)

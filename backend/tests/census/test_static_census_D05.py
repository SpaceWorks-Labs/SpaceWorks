"""Program-wide field, creator, and local-rounding fences with exact exemption drift."""
import ast
import re

import pytest
from django.apps import apps
from django.db import models

from tests.census.exemptions_census_D05 import (
    FIELD_EXEMPTIONS, QUANTIZER_DEFECTS, QUANTIZER_EXEMPTIONS,
)
from tests.census.source_census_D05 import (
    dotted, functions, ledger_creators, quantizers,
)

pytestmark = pytest.mark.area_payments_ledger
MONEY_NAME = re.compile(r"(?:^|_)(?:amount|price|cost|fee)(?:$|_)|_minor$")
MONEY_SLOTS = {"total", "subtotal", "discount_total", "tax_total", "amount_due", "opening_float",
               "variance", "cash_amount", "bank_amount", "expected_cash", "counted_cash"}


def candidate_fields():
    result = {}
    for model in apps.get_models():
        if not model.__module__.startswith("apps."):
            continue
        currency_model = any(field.name in {"currency", "charge_currency"} for field in model._meta.fields)
        for field in model._meta.local_fields:
            numeric = isinstance(field, (models.IntegerField, models.FloatField, models.DecimalField))
            monetary_name = MONEY_NAME.search(field.name) or (currency_model and field.name in MONEY_SLOTS)
            if isinstance(field, models.DecimalField) or (numeric and monetary_name
                    and not field.name.endswith(("_bps", "_stage"))):
                result[f"{model._meta.label}.{field.name}"] = field
    return result


FIELDS = candidate_fields()
LOCAL_QUANTIZERS = quantizers()


def test_exemptions_have_reasons_and_no_stale_or_unclassified_operations():
    assert set(FIELD_EXEMPTIONS) <= set(FIELDS)
    assert set(QUANTIZER_EXEMPTIONS).isdisjoint(QUANTIZER_DEFECTS)
    assert set(LOCAL_QUANTIZERS) <= set(QUANTIZER_EXEMPTIONS) | set(QUANTIZER_DEFECTS)
    assert set(QUANTIZER_EXEMPTIONS) <= set(LOCAL_QUANTIZERS)
    assert set(QUANTIZER_DEFECTS) <= set(functions())
    for registry in (FIELD_EXEMPTIONS, QUANTIZER_EXEMPTIONS, QUANTIZER_DEFECTS):
        assert all(isinstance(reason, str) and reason.strip() and "\n" not in reason
                   for reason in registry.values())


@pytest.mark.parametrize("key", sorted(FIELDS))
def test_every_model_money_amount_is_decimal_with_three_places(key):
    field = FIELDS[key]
    if key in FIELD_EXEMPTIONS:
        assert FIELD_EXEMPTIONS[key].strip()
        minor_units = field.name.endswith("_minor") or key == "payments.Payment.stripe_application_fee_amount"
        assert isinstance(field, models.IntegerField if minor_units else models.DecimalField)
        rate_precision = {"inventory.InventoryProduct.unit_cost": 4, "machines.MachineConsumablePool.unit_cost": 4,
                          "machines.ConsumableCostRecord.unit_price_minor_per_measurement_unit": 10}
        if key in rate_precision:
            assert field.decimal_places == rate_precision[key]
        return
    assert isinstance(field, models.DecimalField), (key, field.__class__.__name__)
    assert field.decimal_places == 3, (key, field.decimal_places)


@pytest.mark.parametrize("key", [pytest.param(key, marks=pytest.mark.xfail(strict=True, raises=AssertionError,
    reason=QUANTIZER_DEFECTS[key])) if key in QUANTIZER_DEFECTS and key not in {
        "payments/refund_policy.py:round_down", "payments/tax/engine.py:q",
        "operations/org_report_fg.py:combine_membership_revenue",
        "operations/reports_completeness_inventory.py:build_inventory_valuation",
        "operations/reports_membership_revenue.py:_space_rows",
    } else key
    for key in sorted(set(LOCAL_QUANTIZERS) | set(QUANTIZER_DEFECTS))])
def test_every_local_quantizer_is_a_reviewed_non_charge_or_shared_helper(key):
    if key in QUANTIZER_EXEMPTIONS:
        assert QUANTIZER_EXEMPTIONS[key].strip()
        return
    fn = functions()[key]
    assert [call for call in fn.calls if isinstance(call.func, ast.Attribute)
            and call.func.attr == "quantize"] == [], f"{fn.path}:{fn.node.lineno} must call quantize_money"


def test_only_ledger_entry_point_constructs_or_inserts_a_payment():
    assert set(ledger_creators()) == {"payments/services.py:create_payment"}
    fn = functions()["payments/services.py:create_payment"]
    assert [fn.resolve(call.func) for call in fn.calls if dotted(call.func).endswith("objects.create")] == [
        "apps.payments.models.Payment.objects.create"]


def test_alias_and_chained_queryset_creators_are_recognized():
    from tests.census.source_census_D05 import Function
    tree = ast.parse("def bad():\n    return P.objects.using('default').create(amount=1)\n")
    fn = Function("synthetic.py", "bad", tree.body[0], {"P": "apps.payments.models.Payment"})
    resolved = [fn.resolve(call.func) for call in fn.calls]
    assert "apps.payments.models.Payment.objects.using.create" in resolved


def test_assigned_manager_and_dynamic_payment_model_are_recognized():
    from tests.census.source_census_D05 import Function
    tree = ast.parse("def bad():\n    model = apps.get_model('payments', 'Payment')\n"
                     "    manager = model.objects\n    return manager.bulk_create([])\n")
    fn = Function("synthetic.py", "bad", tree.body[0], {})
    assert "apps.payments.models.Payment.objects.bulk_create" in [fn.resolve(call.func) for call in fn.calls]

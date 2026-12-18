"""Discover quota consumers from product calls; new consumers need a behavioral case.

The case names are reviewed test bindings, not the discovered operation list. Reading
source (cached once) avoids starting providers or crawling HTTP for every parameter.
"""
import ast
from functools import lru_cache
from pathlib import Path

import pytest

from apps.makerspaces.limit_registry import ENFORCEMENT
from apps.managed_hosting.extra_quotas import SPECS

pytestmark = [pytest.mark.area_payments_ledger, pytest.mark.area_shop]
APPS = Path(__file__).resolve().parents[2] / "apps"
QUOTAS = ("collection_sheet_rows_monthly", "donation_campaigns", "shop_orders_monthly", "shop_products")
CASES = {
    "collection_sheet_rows_monthly": {("payments/collection_sheet.py", "record_sheet")},
    "donation_campaigns": {
        ("payments/donations/views_staff.py", "CampaignListView.post"),
        ("payments/donations/views_staff.py", "CampaignDetailView.patch"),
    },
    "shop_orders_monthly": {("shop/orders_core.py", "create_order")},
    "shop_products": {("shop/services_catalogue.py", "save_product")},
}
PROOFS = {
    "collection_sheet_rows_monthly": (
        ("payments/test_collection_sheet_cx9_wp5r3a.py", "test_quota_zero_and_max_refuse_before_any_row_or_audit"),
        ("payments/test_collection_sheet_cx9_wp5r3a.py", "test_two_sheet_creators_cannot_spend_the_same_last_monthly_row"),
    ),
    "donation_campaigns": (
        ("payments/test_campaign_census_cx9_wp5r3a.py", "test_each_campaign_creator_exact_quota_boundary_retained_rows_and_audit"),
        ("payments/test_cross_audit_decision_races_cx9_wp5.py", "test_campaign_create_and_restore_contend_for_the_same_last_slot"),
    ),
    "shop_orders_monthly": (
        ("shop/test_native_shop_limits_cx7.py", "test_order_and_money_capacity_last_slot_and_next_exact_refusal"),
        ("shop/test_catalogue_limit_concurrency_cx7.py", "test_two_shop_http_creates_at_last_slot_have_one_exact_refusal"),
    ),
    "shop_products": (
        ("shop/test_native_shop_limits_cx7.py", "test_catalogue_quota_accepts_last_product_and_refuses_next"),
        ("shop/test_catalogue_limit_concurrency_cx7.py", "test_two_shop_http_creates_at_last_slot_have_one_exact_refusal"),
    ),
}


def functions(nodes, prefix=""):
    for node in nodes:
        if isinstance(node, ast.ClassDef):
            yield from functions(node.body, prefix + node.name + ".")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield prefix + node.name, node


@lru_cache(maxsize=1)
def quota_consumers():
    found = {key: set() for key in QUOTAS}
    for path in APPS.rglob("*.py"):
        if "migrations" in path.parts:
            continue
        source = path.read_text(encoding="utf-8-sig")
        if not any(key in source for key in QUOTAS) or "check_extra_quota" not in source:
            continue
        for name, node in functions(ast.parse(source).body):
            for call in ast.walk(node):
                if not isinstance(call, ast.Call):
                    continue
                func = call.func
                called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                if called not in {"check_extra_quota", "check_extra_quota_locked"}:
                    continue
                for arg in call.args:
                    if isinstance(arg, ast.Constant) and arg.value in found:
                        found[arg.value].add((path.relative_to(APPS).as_posix(), name))
    return found


@pytest.mark.parametrize("key", QUOTAS)
def test_every_real_quota_consumer_has_a_reviewed_behavioral_case(key):
    assert key in SPECS and key in ENFORCEMENT
    assert quota_consumers()[key] == CASES[key], "Bind every new quota creator to exact boundary/race assertions"
    assert ENFORCEMENT[key][0] in {path for path, _name in quota_consumers()[key]}
    for relative, name in PROOFS[key]:
        path = Path(__file__).resolve().parents[1] / relative
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        assert name in {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}, (key, path, name)

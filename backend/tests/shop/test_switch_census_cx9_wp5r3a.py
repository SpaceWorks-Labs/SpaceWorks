"""Bind the live shop resolver and capability registry to existing exact G5 proofs.

This guard credits the existing HTTP assertions, not merely a route snapshot or a
test filename. A new method, mounting or shop-parent capability needs a case.
"""
import inspect
from functools import lru_cache

import pytest
from django.urls import get_resolver

from apps.makerspaces.capabilities import FEATURES
from tests.modules.switch_matrix_helpers import _methods, _walk
from tests.shop import test_catalogue_routes_cx11b_g5 as catalogue
from tests.shop import test_order_routes_cx11b_g5 as orders
from tests.shop import test_policy_routes_cx11b_g5 as policy
from tests.shop import test_policy_switches_cx11b_p2 as workers
from tests.shop import test_public_member_routes_cx11b_g5 as public
from tests.shop import test_read_policy_routes_cx11b_g5 as reads

pytestmark = pytest.mark.area_shop


def parameters(function, columns):
    for mark in function.pytestmark:
        if mark.name != "parametrize":
            continue
        names = tuple(value.strip() for value in mark.args[0].split(","))
        if set(columns) <= set(names):
            indices = [names.index(value) for value in columns]
            rows = mark.args[1]
            return {tuple((row if len(names) > 1 else (row,))[index] for index in indices) for row in rows}
    raise AssertionError((function.__name__, columns, "missing explicit parameter cases"))


@lru_cache(maxsize=1)
def live_operations():
    rows = []
    for _template, entry in _walk(get_resolver().url_patterns):
        cls = getattr(entry.callback, "cls", None)
        if cls is not None and cls.__module__.startswith("apps.shop."):
            rows.extend((entry.name, method) for method in _methods(entry.callback))
    assert len(rows) == len(set(rows)), "A second mounting needs an independent transport proof"
    return frozenset(rows)


def proof_operations():
    # These values come from the existing parameterized behavioral tests. Their
    # cycle helper checks exact HTTP/code, domain rows, audit and restoration.
    proofs = {}

    def bind(function, rows):
        for row in rows:
            assert row not in proofs, (row, "duplicate proof binding")
            proofs[row] = function

    bind(catalogue.test_catalogue_route_effect_off_fence_standing_and_restore, catalogue.OPERATIONS)
    bind(orders.test_staff_order_route_effect_standing_off_fence_and_restore,
         (("admin-shop-" + suffix, method) for suffix, method, _keys in orders.OPS))
    bind(public.test_public_shop_route_seeded_result_and_independent_switches,
         ((name, method) for name, method, _keys in public.PUBLIC))
    for function in (public.test_member_order_owner_and_other_person_before_during_after_switch,
                     public.test_event_offer_route_result_each_parent_and_standing):
        bind(function, parameters(function, ("name", "method")))
    return proofs


def test_every_live_shop_method_has_an_exact_seeded_switch_retention_and_standing_proof():
    proofs = proof_operations()
    assert set(proofs) == live_operations(), {
        "unproved": sorted(live_operations() - proofs.keys()),
        "stale": sorted(proofs.keys() - live_operations()),
    }
    for function in set(proofs.values()):
        assert parameters(function, ("native",)) == {(False,), (True,)}
        assert "cycle(" in inspect.getsource(function)


POLICIES = {
    "shop.online": public.test_public_shop_route_seeded_result_and_independent_switches,
    "shop.guest_checkout": public.test_guest_order_without_account_uses_real_email_proof_and_independent_switches,
    "shop.holds": policy.test_quote_and_sale_routes_use_each_price_tax_and_hold_policy_and_keep_frozen_rows,
    "shop.member_prices": policy.test_quote_and_sale_routes_use_each_price_tax_and_hold_policy_and_keep_frozen_rows,
    "shop.tax": policy.test_quote_and_sale_routes_use_each_price_tax_and_hold_policy_and_keep_frozen_rows,
    "shop.returns": orders.test_staff_order_route_effect_standing_off_fence_and_restore,
    "shop.cash_up": orders.test_staff_order_route_effect_standing_off_fence_and_restore,
    "shop.event_pickup": public.test_event_offer_route_result_each_parent_and_standing,
    "shop.order_limits": policy.test_every_basket_caller_keeps_the_per_product_limit_rule_and_restores_it,
    "shop.public_stock": policy.test_each_public_product_read_uses_exact_stock_policy_without_discarding_stock,
    "shop.receipts": orders.test_staff_order_route_effect_standing_off_fence_and_restore,
    "shop.reorder": workers.test_reorder_worker_is_inert_off_and_creates_one_retained_procurement_draft_on,
    "shop.bundles": policy.test_each_sale_freezes_the_bundle_policy_and_commits_the_exact_stock_source,
    "shop.consumable_link": policy.test_each_quote_or_sale_refuses_disabled_inventory_link_before_committing_stock,
    "charges.shop": public.test_public_shop_route_seeded_result_and_independent_switches,
    "payments.shop": reads.test_public_summary_independently_reports_every_payment_pickup_and_shop_policy,
}


def test_every_shop_parent_capability_has_an_exact_consumer_policy_proof():
    live = {key for key, definition in FEATURES.items() if definition.parent_module == "shop"}
    assert live == set(POLICIES), "New shop capabilities require consumer behavior, not evaluator-only coverage"
    for key in sorted(live):
        function = POLICIES[key]
        keyed = [mark for mark in function.pytestmark if mark.name == "parametrize"
                 and "key" in mark.args[0].split(",")]
        if keyed:
            assert (key,) in parameters(function, ("key",)), (key, function.__name__)
        else:
            assert repr(key) in inspect.getsource(function) or '"' + key + '"' in inspect.getsource(function)

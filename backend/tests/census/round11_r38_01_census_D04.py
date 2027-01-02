"""Round 38 shard 01 (decision 1119, FIX-W5-B): the stored deadline of a guest's checkout restart.

``shop.checkout_restart.restart_checkout`` refuses an order whose stored ``expires_at`` is ``<= now``. Decision, taken deliberately and
matching every earlier liveness family (``round10_expiry``): the deadline is INCLUSIVE of the instant, i.e. an order is payable strictly
BEFORE ``expires_at`` and dead AT it and after, so the boundary is one microsecond and never a local day. An order with no ``expires_at``
never expires. The proof runs the REAL function with the clock at ``end - 1us``, ``end`` and ``end + 1us`` (``end`` is the scenario day's
end, a different instant from the UTC midnight in all five New York scenarios); gates, payment lookup and the hosted-checkout mint are
replaced because each is a separate module with its own tests (``tests/shop/test_guest_checkout_restart_duxa.py``).
"""
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

URL = "https://pay.example/census-restart"


def restart_deadline(invoke, case, patch):
    from apps.shop import checkout as checkout_module, checkout_restart as module
    from apps.shop.errors import ShopRefused
    from apps.shop.models import ShopOrder

    end = case.bounds[1]
    patch.setattr(module, "write_allowed", lambda space: None)
    patch.setattr(module, "require_feature", lambda space, key_: None)
    patch.setattr(module, "online_rail", lambda space: True)
    patch.setattr(module, "order_payment", lambda order: NS(pk=7, status="pending"))
    patch.setattr(module.audit, "record", lambda *args, **kwargs: None)
    patch.setattr(checkout_module, "checkout_url", lambda payment, **kwargs: URL)
    patch.setattr(module, "lock_makerspaces", lambda *args, **kwargs: None)  # the space below is a stand-in
    space = NS(pk=1)

    def order(expires_at):
        return NS(pk=3, status=ShopOrder.Status.HELD, expires_at=expires_at, buyer_id=None)

    def attempt(row, at):
        freeze(patch, at)
        try:
            return invoke(space, row)
        except ShopRefused as caught:
            return (caught.status_code, caught.detail["code"] if isinstance(caught.detail, dict) else caught.get_codes())

    assert attempt(order(end), end - EDGE) == URL, (case.name, "payable one microsecond before expires_at")
    assert attempt(order(end), end) == (409, "order_not_payable"), (case.name, "dead AT expires_at (inclusive deadline)")
    assert attempt(order(end), end + EDGE) == (409, "order_not_payable"), (case.name, "dead after expires_at")
    assert attempt(order(None), end + EDGE) == URL, (case.name, "no expires_at never expires")


CASES = {key("shop.checkout_restart", "restart_checkout"): callable_case(key("shop.checkout_restart", "restart_checkout"), restart_deadline)}
DATABASE_CASES = set(CASES)

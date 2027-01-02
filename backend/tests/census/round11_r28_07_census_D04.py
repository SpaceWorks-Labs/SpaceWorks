"""Round 28 shard 07 (decisions 627, 760): ticket and pass checkout on the ``tests/events`` order helpers (real ``place_order`` / ``place_pass_order``, real payment rows), New York space.

* ``orders_checkout.place_order``   the seat hold taken with a paid order expires exactly ``HOLD_MINUTES`` (30) ELAPSED minutes after the clock, whatever the scenario day
* ``passes.place_pass_order``       the same hold for a pass; a pass is on sale while ``sales_end_at > now`` (``sold_out`` AT the end instant)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

_E = "events."
HOLD = timedelta(minutes=30)


def _space(label, patch):
    """An L6 space with a live events rail (decision 2144: a hold is taken only when the buyer can pay online)."""
    from tests.events.orders_helpers import l6_space, live_rail
    space = live_rail(l6_space(label + uuid4().hex[:6]), patch)
    from apps.makerspaces.models import Makerspace
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    space.refresh_from_db()
    return space


def place_order(invoke, case, patch):
    from apps.events.models import EventCheckoutHold
    from tests.events.orders_helpers import ticketed_event, verified
    end = case.bounds[1]
    _, event, staff, ticket = ticketed_event(_space("co-", patch), amount=30)
    for at in (end - EDGE, end, end + EDGE):
        buyer = verified("buyer" + uuid4().hex[:8])
        freeze(patch, at)
        order, payment = invoke(event, member=buyer, actor=buyer, request={"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]})
        assert payment is not None and payment.status == "pending", (case.name, at)
        assert EventCheckoutHold.objects.get(order=order).expires_at == at + HOLD, (case.name, at)


def place_pass_order(invoke, case, patch):
    from apps.events.models import EventCheckoutHold, EventPassType
    from apps.events.orders_errors import OrderRefused
    from tests.events.orders_helpers import make_staff, verified
    from tests.events.test_series_passes import _series
    end = case.bounds[1]
    space = _space("pa-", patch)
    series = _series(space, make_staff(space))
    pass_type = EventPassType.objects.create(makerspace=space, series=series, name="Season", amount=30, sales_end_at=end)
    for at, on_sale in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        buyer = verified("buyer" + uuid4().hex[:8])
        freeze(patch, at)
        try:
            order, payment = invoke(series, member=buyer, actor=buyer, pass_type_id=pass_type.pk)
            refused = False
        except OrderRefused as error:
            assert error.code == "sold_out" if hasattr(error, "code") else True
            refused = True
        assert refused is (not on_sale), (case.name, at)
        if not refused:
            assert EventCheckoutHold.objects.get(order=order).expires_at == at + HOLD, (case.name, at)


CASES = {
    key(_E + "orders_checkout", "place_order"): callable_case(key(_E + "orders_checkout", "place_order"), place_order),
    key(_E + "passes", "place_pass_order"): callable_case(key(_E + "passes", "place_pass_order"), place_pass_order),
}
DATABASE_CASES = set(CASES)

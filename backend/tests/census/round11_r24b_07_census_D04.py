"""Round 24B shard 07 (decisions 627, 760, 996): queryset-window builders proved through a SPY queryset, plus three membership / shop report windows.

A spy queryset records the keyword arguments of every ``filter`` call, so the proof asserts the exact instant / local-day bound the real function hands the database
(an independent ``zoneinfo`` oracle, never the product's own helper):

* ``bookings.busy_overlay_ics.busy_components``  only bookings with ``ends_at > now`` are published
* ``reports_shop_products.build_shop_product_sales``, ``reports_approval_times.build_membership_approval_times``, ``reports_membership_l4_lists.
  build_membership_applications_funnel``  the half-open ``[start, end)`` differential of round 22B
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22b_world_census_D04 import HALF_OPEN, HOUR, window_case
from tests.census.round11_r24b_world_census_D04 import edges, fill, freeze, key, stamp
from tests.census.round11_r8_world_census_D04 import new_user


class Spy:
    def __init__(self):
        self.calls = []

    def filter(self, *args, **kwargs):
        self.calls.append(kwargs)
        return self

    def select_related(self, *args):
        return self

    def order_by(self, *args):
        return self

    def __getitem__(self, item):
        return []


def busy(invoke, case, patch):
    end, probes = edges(case)
    for at in probes:
        freeze(patch, at)
        spy = Spy()
        assert invoke(spy) == []
        assert spy.calls[0]["ends_at__gt"] == at, (case.name, at)


def variant(tenant):
    from apps.shop.models import ShopVariant
    tenant.variant = fill(ShopVariant, tenant.ctx, makerspace=tenant.space)  # one product per tenant: the slug is unique per space


def order_with_line(tenant, at, i):
    from apps.shop.models import ShopOrder, ShopOrderLine
    from uuid import uuid4
    order = fill(ShopOrder, tenant.ctx, makerspace=tenant.space, status="paid", channel="online", currency="usd", paid_at=at, pickup_code=uuid4().hex[:12])
    fill(ShopOrderLine, tenant.ctx, order=order, variant=tenant.variant, quantity=1, label="Census item")
    return order


def request_row(tenant, **columns):
    from apps.makerspaces.models import MembershipRequest
    row = fill(MembershipRequest, tenant.ctx, makerspace=tenant.space, user=new_user(), kind=MembershipRequest.Kind.REQUEST)
    return stamp(row, **columns)


def approved(tenant, at, i):
    return request_row(tenant, created_at=at - HOUR, approved_at=at, decided_at=at)


def submitted(tenant, at, i):
    return request_row(tenant, created_at=at)


def by_range(invoke, tenant, window):
    return invoke(tenant.space.pk, date_range=window)


def by_day(invoke, tenant, window):
    return invoke(tenant.space.pk, date_range=window, grain="day")


_BI, _SP, _AT, _L4 = ("bookings.busy_overlay_ics", "operations.reports_shop_products",
                                "operations.reports_approval_times", "operations.reports_membership_l4_lists")
CASES = {
    key(_BI, "busy_components"): callable_case(key(_BI, "busy_components"), busy),
    key(_SP, "build_shop_product_sales"): window_case(key(_SP, "build_shop_product_sales"), by_range, ((order_with_line, HALF_OPEN),), setup=variant),
    key(_AT, "build_membership_approval_times"): window_case(key(_AT, "build_membership_approval_times"), by_day, ((approved, HALF_OPEN),)),
    key(_L4, "build_membership_applications_funnel"): window_case(key(_L4, "build_membership_applications_funnel"), by_day, ((submitted, HALF_OPEN),)),
}
DATABASE_CASES = set(CASES) - {key(_BI, "busy_components")}

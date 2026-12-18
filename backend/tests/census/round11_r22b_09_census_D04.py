"""Round 22B shard 09 (decisions 627, 760, 898): loan waitlist offers.

* ``waitlist.offer_next``                 the head waiting entry is offered a unit hold at ``now`` and the offer lapses an ELAPSED
                                          ``waitlist_offer_hours`` later (exact ``timedelta`` maths across a DST change, never a wall-clock hour)
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r22b_world_census_D04 import freeze, tenants
from tests.census.round11_r8_world_census_D04 import new_user, product_of
from tests.census.scenarios_census_D04 import EDGE, key


def offer_next(invoke, case, patch):
    from apps.hardware_requests import notifications_loans
    from apps.hardware_requests.models_loans import LoanReservationPolicy, LoanWaitlistEntry
    from apps.inventory.models import InventoryProduct
    from apps.makerspaces import platform
    patch.setattr(platform, "feature_enabled", lambda space, feature, *a, **k: True)
    patch.setattr(notifications_loans, "notify_waitlist_offer", lambda entry: None)
    end = case.bounds[1]
    for now in (end - EDGE, end, end + EDGE):
        own, _ = tenants(mk_world(case))
        product = product_of(own)
        InventoryProduct.objects.filter(pk=product.pk).update(total_quantity=5, available_quantity=5)
        hours = LoanReservationPolicy.for_makerspace(own.space).waitlist_offer_hours
        head = LoanWaitlistEntry.objects.create(makerspace=own.space, product=product, user=new_user(), quantity=1)
        second = LoanWaitlistEntry.objects.create(makerspace=own.space, product=product, user=new_user(), quantity=1)
        freeze(patch, now)
        offered = invoke(product.pk)
        assert offered == [head.pk, second.pk], (case.name, now, offered)
        head.refresh_from_db()
        assert head.status == "offered" and head.held_quantity == 1 and head.offered_at == now, (case.name, now)
        assert head.offer_expires_at == now + timedelta(hours=hours), (case.name, now)
        assert (head.offer_expires_at - head.offered_at).total_seconds() == hours * 3600, (case.name, "elapsed hours across DST")


_OFFER = key("hardware_requests.waitlist", "offer_next")
CASES = {_OFFER: callable_case(_OFFER, offer_next)}
DATABASE_CASES = {_OFFER}

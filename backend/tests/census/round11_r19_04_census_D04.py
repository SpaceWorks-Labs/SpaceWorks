"""Round 19 shard 04 (decisions 627, 760): warranty expiry notices and the supervised-session dashboard tile - both are LOCAL-day windows.

* ``notice_wiring._eligible_warranty`` / ``notice_wiring_sweeps.run_warranty_notices``  "today" is the space-LOCAL date: a warranty ending ``today`` is still expiring soon
  until local midnight (``warranty_expires_on < today`` is expired), and the 30-day look-ahead opens at local midnight (``expires_on <= today + 30``)
* ``dashboard_attention_wiring.supervised_items``  the tile counts sessions opened in ``[local midnight, next local midnight)`` (23 / 25 hours on a DST day)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest import mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r18_world_census_D04 import NY, day_of, oracle_midnight
from tests.census.round11_r19_world_census_D04 import EDGE, mk_world, stored
from tests.census.scenarios_census_D04 import key

SOON = 30


def _local_date(value):
    return value.astimezone(NY).date()


def _warranty(on_of):
    """A warranty on a fresh asset of the tenant; the expiry DATE is derived from the probe instant."""
    def build(tenant, value):
        from apps.inventory.models import InventoryAsset, InventoryProduct
        from apps.warranty.models import Warranty
        product = tenant.world.base.objects["product"]
        asset = fill(InventoryAsset, {**tenant.ctx, InventoryProduct: product}, makerspace=tenant.space, product=product)
        return Warranty.objects.create(makerspace=tenant.space, asset=asset, warranty_expires_on=on_of(value))
    return build


_ENDS_TODAY = _warranty(lambda value: _local_date(value - EDGE))  # still "today" at end - 1us, "yesterday" from end
_OPENS_SOON = _warranty(lambda value: _local_date(value) + timedelta(days=SOON))  # enters the 30-day window at the local midnight ``value``


def _eligible(invoke, tenant, at, row):
    from apps.hardware_requests.notifications_p2 import revision
    envelope = NS(makerspace=tenant.space, makerspace_id=tenant.space.pk, source_id=str(row.pk), audience="staff",
                  revision=revision(row.pk, row.warranty_expires_on))
    result = invoke(envelope)
    assert invoke(NS(**{**vars(envelope), "audience": "member"})) is False  # staff-only notice
    return result


def _sweep(invoke, tenant, at, row):
    from apps.operations import notice_wiring
    seen = []
    with mock.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda feature, *_rest: {tenant.space.pk}), \
            mock.patch("apps.makerspaces.platform.feature_enabled", lambda space, feature: True), \
            mock.patch.object(notice_wiring, "notify_warranty_expiring", lambda warranty: seen.append(warranty.pk)):
        counts = invoke(now=at)
    assert counts["notified"] == len(seen), (counts, seen)
    return row.pk in seen


def _item_count(items):
    return items[0]["count"] if items else 0


def supervised(invoke, case, patch):
    from apps.machines import supervised as supervised_module
    from apps.machines.models import Machine, MachineType, SupervisedSession
    w = mk_world(case)
    start, end = case.bounds
    machine = Machine.objects.create(makerspace=w.space, machine_type=MachineType.objects.create(makerspace=w.space, slug="census", name="Census"), name="Census machine")
    patch.setattr(supervised_module, "supervised_on", lambda space: True)  # the feature switch is not the subject
    for opened, counted in ((start - EDGE, 0), (start, 1), (end - EDGE, 1), (end, 0)):
        SupervisedSession.objects.filter(makerspace=w.space).delete()
        fill(SupervisedSession, w.ctx, makerspace=w.space, machine=machine, instructor=w.actor, opened_at=opened, closed_at=opened)
        assert _item_count(invoke(w.actor, w.space, start + timedelta(hours=1))) == counted, (case.name, opened)
    # the instant used as "now" picks the day: the last microsecond of the local day and the first of the next
    SupervisedSession.objects.filter(makerspace=w.space).delete()
    fill(SupervisedSession, w.ctx, makerspace=w.space, machine=machine, instructor=w.actor, opened_at=start, closed_at=start)
    assert _item_count(invoke(w.actor, w.space, end - EDGE)) == 1 and _item_count(invoke(w.actor, w.space, end)) == 0, case.name
    assert oracle_midnight(day_of(case)) == start


_E = key("operations.notice_wiring", "_eligible_warranty")
_S = key("operations.notice_wiring_sweeps", "run_warranty_notices")
_D = key("operations.dashboard_attention_wiring", "supervised_items")
_CHECKS = ((_ENDS_TODAY, "live_gt", timedelta()), (_OPENS_SOON, "due_lte", timedelta()))
CASES = {
    _E: stored(_E, _CHECKS, lambda invoke, tenant, at, row: _eligible(invoke, tenant, at, row), scoped=False, flag=True),
    _S: stored(_S, _CHECKS, _sweep, scoped=False, flag=True),
    _D: callable_case(_D, supervised),
}
DATABASE_CASES = set(CASES)

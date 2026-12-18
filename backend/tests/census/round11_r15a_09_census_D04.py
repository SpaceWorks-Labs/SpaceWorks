"""Round 15 lane A shard 09 (decisions 760, 898): the daily stock observation - one snapshot per product per LOCAL day.

The observation day is the space's LOCAL date (New York), never the UTC date: observed one microsecond before the local midnight it belongs to the scenario day, AT the midnight to the next local day.
Expectations come from the scenario instants. The snapshot rows are the oracle; the Celery wrapper and its Beat entry are credited through ``snapshot_inventory_stock`` by the family mechanism.

* ``availability_stock.observe_stock``  one space, the real locked observation
* ``stock_snapshots.snapshot_inventory_stock``  the tenant fan-out (source gate, servable spaces only), same two probes
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import tenants
from tests.census.round11_r8_world_census_D04 import product_of
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def _days(product):
    from apps.inventory.models_tracking import InventoryStockSnapshot
    return set(InventoryStockSnapshot.objects.filter(product=product).values_list("local_day", flat=True))


def _observed(call):
    def exercise(invoke, case, patch):
        end = case.bounds[1]
        own = tenants(mk_world(case))[0]
        product = product_of(own)
        assert _days(product) == set(), case.name
        call(invoke, own, end - EDGE)
        assert _days(product) == {case.date}, case.name
        call(invoke, own, end)
        assert _days(product) == {case.date, case.date + DAY}, case.name
    return exercise


def _beat_of_thin_task(task, function_key):
    """The task is not a census operation, so the family cannot credit its Beat key: apply the same two reviewed adapters (thin wrapper + Beat name) to the Beat key itself."""
    def run(scenario, patch):
        import tests.census.registry_census_D04 as registry
        from tests.census.adapters import d04_delegation as delegation
        from tests.census.adapters.d04_family import beat_adapter, delegation_adapter
        found = delegation.thin_wrapper(function_key)
        assert found is not None, function_key
        assert delegation.beat_function(task) == function_key, task
        assert found.target in registry.CASES, (task, found.target)
        delegation_adapter(found)(scenario, patch)
        beat_adapter(task, function_key)(scenario, patch)
    return run


_O, _S = "inventory.availability_stock", "inventory.stock_snapshots"
CASES = {
    key(_O, "observe_stock"): callable_case(key(_O, "observe_stock"), _observed(lambda invoke, own, at: invoke(own.space, now=at))),
    key(_S, "snapshot_inventory_stock"): callable_case(key(_S, "snapshot_inventory_stock"), _observed(lambda invoke, own, at: invoke(now=at))),
    "beat::apps.inventory.tasks.snapshot_stock_task": _beat_of_thin_task("apps.inventory.tasks.snapshot_stock_task", "apps/inventory/tasks.py::snapshot_stock_task"),
}
DATABASE_CASES = set(CASES) - {"beat::apps.inventory.tasks.snapshot_stock_task"}

"""Round 11 round-10 shard 05 (decision 832): report builders that bucket by the space's LOCAL day - ONE bucketed builder.

Every row here stores a source row at ``start - 1us``, ``start``, ``end - 1us`` and ``end`` of the New York scenario day and
calls the REAL builder (``round11_r10_world.bucketed``): the day labels must be the local days ``-1 / 0 / 0 / +1`` (never the
UTC date) and a ``(start, end)`` range keeps only ``[start, end)``. Only the maker and the one-line extractor differ:

* ``reports_ab_activity.build_qr_scans``                    ``QrScanEvent.created_at``
* ``reports_ab_movements.build_inventory_control``          ``QrPrintBatch.created_at``
* ``reports_ab_movements.build_stock_transfers``            ``StockTransfer.created_at`` (through its line)
* ``reports_ab_movements.build_stocktake_variance``         ``StocktakeSession.completed_at`` (through its line)
* ``reports_ab_procurement.build_procurement_performance``  ``ToBuyItem.created_at``
* ``reports_machine_maintenance_v2.build_maintenance_activity``  ``MaintenanceLog.performed_at``
* ``reports_maintenance.build_maintenance_activity``        the log range clip, and ``overdue`` against the LOCAL today
"""
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_mm_world_census_D04 import local_clock, new_machine
from tests.census.round11_r10_world_census_D04 import bucketed_case
from tests.census.round11_r5_world_census_D04 import make, tenants
from tests.census.round11_r8_world_census_D04 import product_of
from tests.census.scenarios_census_D04 import EDGE, key


def _transfer(tenant, value):
    from apps.operations.models import StockTransfer, StockTransferLine
    row = fill(StockTransfer, tenant.ctx, makerspace=tenant.space, reason="census")
    stamp(row, created_at=value)
    return fill(StockTransferLine, tenant.ctx, transfer=row, product=product_of(tenant), quantity=1)


def _stocktake(tenant, value):
    from apps.operations.models import StocktakeLine, StocktakeSession
    session = fill(StocktakeSession, tenant.ctx, makerspace=tenant.space, status="completed", completed_at=value)
    return fill(StocktakeLine, tenant.ctx, stocktake=session, product=product_of(tenant), expected_quantity=1,
                counted_quantity=1, variance_quantity=0)


def _log(tenant, value):
    from apps.maintenance.models import MaintenanceLog
    machine = new_machine(tenant.space, "log")[1]
    return fill(MaintenanceLog, tenant.ctx, machine=machine, performed_at=value)


def _periods(field, weight):
    return lambda result: [(row["period"], row[weight]) for row in result.records if row.get(field) is not None]


def _batch_rows(result):
    return [(row["period"], row["count"]) for row in result.records if row["module_key"] == "qr_print_batches"
            and row["metric_key"] == "batch_trend"]


def _log_rows(result):
    return [(row["period"], row["log_count"]) for row in result.records if row.get("period") and row.get("log_count")]


def maintenance_v1(invoke, case, patch):
    from apps.maintenance.models import MaintenanceLog, MaintenanceSchedule
    own = tenants(mk_world(case))[0]
    start, end = case.bounds
    machine = new_machine(own.space, "act")[1]
    for at in (start - EDGE, start, end - EDGE, end):
        fill(MaintenanceLog, own.ctx, machine=machine, performed_at=at)
    MaintenanceSchedule.objects.create(machine=machine, description="census", interval_days=7, next_due=case.date)
    for at, overdue in ((end - EDGE, 0), (end, 1)):
        local_clock(patch, at)
        from django.utils import timezone
        patch.setattr(timezone, "now", lambda at=at: at)
        row = [r for r in invoke(own.space.pk, date_range=(start, end)).records if r["machine_id"] == machine.pk][0]
        assert (row["log_count"], row["overdue_schedules"]) == (2, overdue), (case.name, at)  # [start, end)
    full = [r for r in invoke(own.space.pk).records if r["machine_id"] == machine.pk][0]
    assert full["log_count"] == 4, case.name


def _scan(tenant, value):
    from apps.boxes.models import QrCode, QrScanEvent
    code = fill(QrCode, tenant.ctx, makerspace=tenant.space, target_type="box", target_id=uuid4().int % 2_000_000_000 + 1)
    return fill(QrScanEvent, tenant.ctx, makerspace=tenant.space, qr_code=code)  # created_at: the frozen clock (the table is immutable)


_AB = "operations.reports_ab_movements"
_TABLE = (
    ("operations.reports_ab_activity", "build_qr_scans", _scan,
     _periods("period", "count"), {}),
    (_AB, "build_inventory_control", make("apps.operations.models.QrPrintBatch", "created_at", title="census"),
     _batch_rows, {}),
    (_AB, "build_stock_transfers", _transfer, _periods("period", "line_count"), {}),
    (_AB, "build_stocktake_variance", _stocktake, _periods("period", "expected_quantity"), {}),
    ("operations.reports_ab_procurement", "build_procurement_performance",
     make("apps.procurement.models.ToBuyItem", "created_at", name="census", kind="hardware"),
     _periods("period", "items"), {}),
    ("operations.reports_machine_maintenance_v2", "build_maintenance_activity", _log, _log_rows, {}),
)
CASES = {key(module, name): bucketed_case(key(module, name), maker, extract, **options)
         for module, name, maker, extract, options in _TABLE}
CASES[key("operations.reports_maintenance", "build_maintenance_activity")] = callable_case(
    key("operations.reports_maintenance", "build_maintenance_activity"), maintenance_v1)
DATABASE_CASES = set(CASES)

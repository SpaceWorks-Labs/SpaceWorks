"""FIX-839 (D03 lane B races): source-shape guards. Each fails if the lock / condition is removed."""
import pytest

from tests.fix839_shapes import assert_shape

CASES = [
    ('apps/operations/views_containers.py', 'ContainerDetailView.perform_update', ('select_for_update()',)),
    ('apps/operations/views_report_schedules.py', 'ReportScheduleDetailView.patch', ('select_for_update()', 'transaction.atomic()')),
    ('apps/operations/views_stocktake_discipline.py', 'StocktakeScheduleDetailView.perform_update', ('select_for_update()',)),
    ('apps/operations/views_stocktake_discipline.py', 'StocktakeScheduleListView.perform_create', ('require_module_locked',)),
    ('apps/operations/cloud_quotas/sampling.py', '_save_sample', ('pg_advisory_xact_lock', 'transaction.atomic()')),
]


@pytest.mark.parametrize("path,name,needles", CASES, ids=[c[1] for c in CASES])
def test_lock_or_condition_is_kept(path, name, needles):
    assert_shape(path, name, *needles)

"""D04: a delivery's link is kept until the later of its two ends, never shortened."""
from datetime import timedelta

from tests.census.round11_r40a_00_census_D04 import STEPS, case_of, no_db, nothing, row, table


def keep_until(invoke, case, patch):
    from apps.operations import report_delivery_mail as module
    from apps.operations.models_report_schedules import ReportDelivery
    no_db(patch)
    patch.setattr(module, "lock_makerspaces", nothing)
    for step in STEPS:
        held = row(1, expires_at=case.now + step)
        other = row(9, expires_at=case.now - timedelta(days=1))
        table(patch, ReportDelivery, held, other)
        invoke(1, 2, case.now)
        assert held.expires_at == max(case.now, case.now + step), (case.name, step)
        assert other.expires_at == case.now - timedelta(days=1), case.name


CASES = dict((case_of("operations.report_delivery_mail", "_keep_file_until", keep_until),))

"""line-operations-01-r3 F4: the report-rollup backfill command's failure stamp, at the elapsed-instant boundary.

* ``management.commands.backfill_report_rollups.Command.handle``  reads the clock once per space (``started_at``)
  before finalising; when finalising raises, ``record_rollup_failure`` stamps ``last_error_code = "rollup_failed"``
  and one ``report.rollup_failed`` audit UNLESS the cursor's ``last_success_at >= started_at`` (INCLUSIVE: a run
  that succeeded at the very instant this one started is not overwritten). One microsecond earlier is stamped.

The operator check, the scheduled-scope list and the tenant-move gate are not part of the time contract and are
replaced by pass-throughs; finalisation is replaced by a failure. The cursor state is seeded before the run,
because a stamp written inside the command's failing ``transaction.atomic`` is rolled back with it.
"""
from contextlib import contextmanager

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def backfill(invoke, case, patch):
    from django.core.management.base import CommandError

    from apps.audit.models import AuditLog
    from apps.operations.management.commands import backfill_report_rollups as module
    from apps.operations.models import ReportRollupCursor
    from apps.operations.report_rollups import SOURCE_MODULE

    @contextmanager
    def admitted(makerspace_id, *, operation, counts):
        yield True

    def failing(makerspace, **_options):
        raise RuntimeError("census: finalisation failed")

    at = case.bounds[1]
    # (last success before the run, stamped?): none and one microsecond early are stamped; the same instant is not.
    for last_success, stamped in ((None, True), (at - EDGE, True), (at, False)):
        world = seed_world(case.now)
        space = world.space
        ReportRollupCursor.objects.create(makerspace=space, source_module=SOURCE_MODULE, last_success_at=last_success)
        patch.setattr(module, "require_operator", lambda user: user)
        patch.setattr(module, "live_space_ids", lambda module_key, _ids=(space.pk,): list(_ids))
        patch.setattr(module, "fanout_tenant_write", admitted)
        patch.setattr(module, "finalize_evidence_rollups", failing)
        freeze(patch, at)
        with pytest.raises(CommandError):
            invoke(module.Command(), operator_id=world.actor.pk, makerspace=space.pk, start=None, through=None)
        cursor = ReportRollupCursor.objects.get(makerspace=space, source_module=SOURCE_MODULE)
        audits = AuditLog.objects.filter(makerspace=space, action="report.rollup_failed").count()
        assert (cursor.last_error_code, audits) == (("rollup_failed", 1) if stamped else ("", 0)), (
            case.name, last_success)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("operations.management.commands.backfill_report_rollups", "Command.handle", backfill),
))
DATABASE_CASES = set(CASES)

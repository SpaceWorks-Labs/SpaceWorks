"""Round 14 shard 06 (decisions 760, 898): the audit-verification world - an active run whose worker stopped reporting.

``audit.verification_runs.close_stale_runs``: a run whose latest event is active (RUNNING) is closed as TIMED_OUT once that event is older than ``HARD_TIME_LIMIT + STALE_GRACE_SECONDS`` ELAPSED seconds
(``created_at <= now - 180 s``, inclusive). Run and event rows are append-only, so the event is born at the boundary value under a frozen clock; the oracle is the run's new latest event.
"""
from datetime import timedelta

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r14_world_census_D04 import at, born
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.scenarios_census_D04 import key


def _run(tenant, value):
    from apps.audit.models_verification_runs import AuditVerificationRun, AuditVerificationRunEvent
    run = fill(AuditVerificationRun, tenant.ctx, makerspace=tenant.space, snapshot_max_id=1, filter_fingerprint="0" * 64, created_at=value)
    # The order guard trigger wants QUEUED(0) as every run's first event; the RUNNING event under test follows it.
    with at(value - timedelta(hours=1)):
        fill(AuditVerificationRunEvent, tenant.ctx, run=run, state="QUEUED", attempt=0)
    return run


_ACTIVE = born("apps.audit.models_verification_runs.AuditVerificationRunEvent", "created_at", state="RUNNING", attempt=1, run=_run)


def _closed(invoke, tenant, instant, row):
    invoke(tenant.space.pk, now=instant)
    return {row.pk} if row.run.events.order_by("-pk").first().state == "TIMED_OUT" else set()


def _window():
    from apps.audit.verification_runs import HARD_TIME_LIMIT, STALE_GRACE_SECONDS
    return timedelta(seconds=HARD_TIME_LIMIT + STALE_GRACE_SECONDS)


_V = "audit.verification_runs"
CASES = {key(_V, "close_stale_runs"): liveness(key(_V, "close_stale_runs"), ((_ACTIVE, "due_lte", _window),), _closed, scoped=False, per_probe=True)}
DATABASE_CASES = set(CASES)

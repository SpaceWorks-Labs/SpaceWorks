"""D04 scheduler progress operations surfaced by the full inventory comparison."""
from datetime import timedelta
from types import SimpleNamespace

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import key


def stale_progress(invoke, case, patch):
    end = case.bounds[1]
    last = end - timedelta(seconds=123)
    for at, stale in zip(edges(case), (False, False, True), strict=True):
        assert invoke(last, at, 41) is stale, at
    assert invoke(None, end, 41) is True


def managed_progress(invoke, case, patch):
    from django.test import override_settings

    from apps.operations.cloud_jobs import catalog
    from apps.operations.models import CloudTaskState

    free_tick_seconds = 600
    with override_settings(FREE_TICK_INTERVAL_SECONDS=free_tick_seconds):
        patch.setattr(catalog, "periodic_catalog", lambda: (SimpleNamespace(minutes=5), SimpleNamespace(minutes=2)))
        end = case.bounds[1]
        freeze(patch, end)
        CloudTaskState.objects.create(key="d04-disabled", status="disabled", last_completed_at=end)
        assert invoke("free") is True
        assert invoke("full") is True
        earlier = CloudTaskState.objects.create(key="d04-earlier", last_completed_at=end - timedelta(hours=1))
        latest = CloudTaskState.objects.create(key="d04-latest", status="completed")
        for profile, window in (("free", timedelta(seconds=free_tick_seconds * 3)), ("full", timedelta(minutes=6))):
            CloudTaskState.objects.filter(pk=latest.pk).update(last_completed_at=end - window)
            for at, stale in zip(edges(case), (False, False, True), strict=True):
                freeze(patch, at)
                assert invoke(profile) is stale, (profile, at)
        earlier.refresh_from_db()
        assert earlier.last_completed_at == end - timedelta(hours=1)


_PROGRESS = key("operations.platform_signals", "scheduler_progress_stale")
_MANAGED = key("operations.deployment_projection", "_managed_scheduler_stale")
CASES = {
    _PROGRESS: callable_case(_PROGRESS, stale_progress),
    _MANAGED: callable_case(_MANAGED, managed_progress),
}
DATABASE_CASES = {_MANAGED}

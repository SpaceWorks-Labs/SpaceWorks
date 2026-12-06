"""Round 23 shard 04 (decisions 627, 760): the events asset worker on a CONSTRUCTED ``AssetJob`` (participant asset + work row, fake storage, the r16 ``edit`` boundary double).

The lexical closures (``AssetJob.run.heartbeat`` / ``.failed``, ``AssetJob.cleanup.cleaned``) cannot be called alone, so each key is proven by driving the owning method of a real job
over the real persisted ``HackathonParticipantAsset`` / ``SubmissionAssetWork`` rows; only storage, quota and the cross-lane boundary are doubles.

* ``AssetJob.cleanup`` / ``.cleaned``  bytes are deleted only once ``now >= last_activity_at + 16 min`` (503 before); the clean stamps ``deleted_at = now`` and retries ``now + 6 h``
* ``AssetJob.run.heartbeat``           the lease is renewed only after 30 ELAPSED seconds since the last renewal (``now + 5 min`` then)
* ``AssetJob.run`` / ``.failed``       a 4xx storage failure rejects the asset at ``expired_at = now`` and retries ``now + 5 min``; a 5xx leaves the asset retryable
"""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE, key

MIN, DAY = timedelta(minutes=1), timedelta(days=1)
_A = "events.submissions.asset_jobs"


def _job_world(case, patch, *, state, last_activity_at, lease_until=None, token=None):
    from apps.events.models import Event
    from apps.events.submissions import asset_jobs
    from apps.events.submissions.models_assets import HackathonParticipantAsset, SubmissionAssetWork
    end = case.bounds[1]
    tenant = tenants(mk_world(case))[0]
    event = fill(Event, tenant.ctx, makerspace=tenant.space, status="published", starts_at=end + 400 * DAY, ends_at=end + 401 * DAY)
    asset = fill(HackathonParticipantAsset, tenant.ctx, event=event, member=tenant.member, kind="resume", extension="pdf", subtype="pdf",
                 declared_bytes=1, effective_cap=1, reserved_bytes=0, state=state)
    HackathonParticipantAsset.objects.filter(pk=asset.pk).update(last_activity_at=last_activity_at)
    work = fill(SubmissionAssetWork, tenant.ctx, participant_asset=asset, state="pending", lease_until=lease_until, lease_token=token)
    asset.refresh_from_db()

    @contextmanager
    def locked(**kwargs):
        yield NS(event=NS(makerspace=tenant.space), group_caps={})
    patch.setattr(asset_jobs, "boundary", lambda: NS(locked=locked, storage_pool_locked=lambda **kwargs: None))
    patch.setattr(asset_jobs, "usage_locked", lambda ctx: NS(expires_at=None))
    patch.setattr(asset_jobs, "release_after_cleanup", lambda *args, **kwargs: None)
    patch.setattr(asset_jobs, "delete_keys", lambda storage, keys: None)
    patch.setattr("apps.makerspaces.storage_events_programme.refresh_obligation_locked", lambda asset: None)
    return end, event, asset, work


def _job(event, asset, storage):
    from apps.events.submissions import asset_jobs
    return asset_jobs.AssetJob(actor=None, event_id=event.pk, team_id=None, asset_id=asset.pk, participant=True, storage=storage)


def cleanup(scenario, patch):
    from apps.events.submissions.errors import SubmissionError
    end = scenario.bounds[1]
    for at, refused in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        token = uuid4()
        _, event, asset, work = _job_world(scenario, patch, state="expiring", last_activity_at=end - 16 * MIN, lease_until=end + 400 * DAY, token=token)
        job = _job(event, asset, NS())
        job.token = token
        freeze(patch, at)
        try:
            job.cleanup(asset)
            got = False
        except SubmissionError as error:
            assert (error.code, error.status) == ("write_grant_still_live", 503), (scenario.name, at)
            got = True
        assert got is refused, (scenario.name, at)
        asset.refresh_from_db(), work.refresh_from_db()
        if refused:
            assert asset.deleted_at is None and work.state == "pending", (scenario.name, at)
        else:
            assert (asset.deleted_at, asset.state, work.state, work.next_attempt_at) == (at, "expired", "verify_absence", at + 6 * 60 * MIN), (scenario.name, at)


def _run(scenario, patch, *, fail_status=None):
    """``run`` on a reserved asset: the storage double advances the frozen clock around the 30 s heartbeat edge, then optionally fails."""
    from apps.events.submissions.errors import SubmissionError
    end = scenario.bounds[1]
    token = uuid4()
    _, event, asset, work = _job_world(scenario, patch, state="reserved", last_activity_at=end - DAY)
    seen = {}

    class Storage:
        def initialize(self, row, *, now):
            started = now
            for step, renewed in ((timedelta(seconds=30) - EDGE, False), (timedelta(seconds=30), True)):
                freeze(patch, started + step)
                self.on_progress()
                work.refresh_from_db()
                seen[step] = work.lease_until
                expected = started + timedelta(seconds=30) + 5 * MIN if renewed else started + 5 * MIN
                assert work.lease_until == expected, (scenario.name, step, work.lease_until, expected)
            if fail_status is not None:
                freeze(patch, started + 2 * MIN)
                seen["failed_at"] = started + 2 * MIN
                raise SubmissionError("census_failure", fail_status)
            return {"method": "POST"}, "upload-1", 1
    job = _job(event, asset, Storage())
    job.token = token
    at = end
    freeze(patch, at)
    try:
        got = job.run(scan_options={})
        error = None
    except SubmissionError as exc:
        got, error = None, exc
    asset.refresh_from_db(), work.refresh_from_db()
    if fail_status is None:
        assert error is None and got == {"method": "POST"} and asset.state == "uploading" and work.state == "waiting", (scenario.name, got, error)
        return
    assert (error.code, error.status) == ("census_failure", fail_status), (scenario.name, error)
    failed_at = seen["failed_at"]
    assert (work.last_code, work.next_attempt_at, work.state) == ("census_failure", failed_at + 5 * MIN, "pending"), (scenario.name, work.next_attempt_at)
    if fail_status < 500:
        assert (asset.state, asset.expired_at) == ("rejected", failed_at), (scenario.name, asset.state, asset.expired_at)
    else:
        assert (asset.state, asset.expired_at) == ("reserved", None), (scenario.name, asset.state, asset.expired_at)


def run_heartbeat(scenario, patch):
    _run(scenario, patch)


def run_failed(scenario, patch):
    _run(scenario, patch, fail_status=400)
    _run(scenario, patch, fail_status=503)


CASES = {
    key(_A, "AssetJob.cleanup"): cleanup,
    key(_A, "AssetJob.cleanup.cleaned"): cleanup,
    key(_A, "AssetJob.run"): run_failed,
    key(_A, "AssetJob.run.failed"): run_failed,
    key(_A, "AssetJob.run.heartbeat"): run_heartbeat,
}
DATABASE_CASES = set(CASES)

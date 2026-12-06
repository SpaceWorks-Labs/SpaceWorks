"""Round 28 shard 10 (decisions 627, 760): event asset retention rows on the r23 ``_job_world`` (real participant asset + work row, New York space).

* ``submissions.cleanup_schedule.enqueue_abandoned_locked``  an upload nobody touched for 24 ELAPSED hours is abandoned (``last_activity_at < now - 24 h``, strict): exactly 24 h old is kept, one tick more is
                                                            aborted with ``expired_at = now`` and its cleanup work is re-armed for ``now``
* ``submissions.portability.asset_import_values``            an imported asset that is not ``ready`` / ``expired`` is stamped aborted and deleted AT the import instant (an earlier ``expired_at`` is kept);
                                                            a ready one keeps its retention timestamps and is charged its actual bytes only
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_04_census_D04 import _job_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)
_S = "events.submissions."


def enqueue(invoke, case, patch):
    from apps.events.submissions.models_assets import HackathonParticipantAsset, SubmissionAssetWork
    end = case.bounds[1]
    for at, aborted in zip((end - EDGE, end, end + EDGE), (False, False, True), strict=True):
        _, event, asset, work = _job_world(case, patch, state="uploading", last_activity_at=end - 24 * HOUR)
        freeze(patch, at)
        invoke(event=event, now=at)
        row = HackathonParticipantAsset.objects.get(pk=asset.pk)
        assert (row.state == "aborted") is aborted, (case.name, at, row.state)
        if aborted:
            assert row.expired_at == at, (case.name, at)
            got = SubmissionAssetWork.objects.get(pk=work.pk)
            assert (got.state, got.next_attempt_at) == ("pending", at), (case.name, at)


def import_values(invoke, case, patch):
    now = case.bounds[1]
    freeze(patch, now)
    earlier = now - 3 * HOUR
    base = {"state": "uploading", "actual_bytes": 9, "expired_at": None, "reserved_bytes": 4}
    got = invoke(base)
    assert (got["state"], got["expired_at"], got["deleted_at"], got["failure_code"]) == ("aborted", now, now, "upload_not_portable"), case.name
    assert got["charged_bytes"] == 0 and got["reserved_bytes"] == 0 and got["upload_not_after"] is None, case.name
    assert invoke({**base, "expired_at": earlier})["expired_at"] == earlier, case.name  # the source's earlier timestamp is never replaced
    ready = invoke({**base, "state": "ready", "expired_at": earlier})
    assert (ready["state"], ready["expired_at"], ready["charged_bytes"], "deleted_at" in ready) == ("ready", earlier, 9, False), case.name
    assert invoke({**base, "state": "expired"})["charged_bytes"] == 0 and invoke({**base, "state": "expired"})["state"] == "expired", case.name


def _k(module, name):
    return key(_S + module, name)


CASES = {
    _k("cleanup_schedule", "enqueue_abandoned_locked"): callable_case(_k("cleanup_schedule", "enqueue_abandoned_locked"), enqueue),
    _k("portability", "asset_import_values"): callable_case(_k("portability", "asset_import_values"), import_values),
}
DATABASE_CASES = {_k("cleanup_schedule", "enqueue_abandoned_locked")}

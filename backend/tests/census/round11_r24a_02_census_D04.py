"""Round 24A shard 02 (decisions 627, 760, 898): saved details - exports, intents and resumes.

Every rule is an ELAPSED duration or an instant comparison (never a tenant day); each proof stores the row at the scenario's local-midnight instant ``end`` and runs the real function at ``end - 1us / end``.

* ``exports.create_export``        the job expires ``now + 24 h``;  ``exports.build_export`` publishes only while ``expires_at > now`` (strict) and reclaims a ``building`` job only when ``started_at < now - 15 min``
* ``downloads.own_export``         an export is refused (410) from the instant ``expires_at <= now`` (inclusive)
* ``intents.prepare_saved_detail_intent`` 60 s preparation;  ``insert_prepared_locked`` refuses ``now >= expires_at`` and stores ``now + 7 d``;  ``apply_intent`` fails an intent ``expires_at <= now``
* ``lifecycle.expire_intents_and_receipts``  pending intents expire inclusive; command receipts are dropped only when ``created_at < now - 30 d``
* ``storage.initialize``           the upload descriptor lives 10 minutes
* ``assets.validate_resume``       a claim younger than 15 min (``updated_at > now - 15 min``) is not stolen
* ``resume_retirement.retire_unreferenced_resumes``  an unselected asset is retired at ``created_at <= now - 24 h`` and re-checked in 6 h
* ``downloads.stream_response``    the stream deadline is ``min(now + 120 s, expires_at, token exp)``
"""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.round11_r24a_world_census_D04 import sd_asset, sd_intent, sd_owner
from tests.census.scenarios_census_D04 import key


def _job_from(result):
    from apps.accounts.saved_details.models import AccountSavedDetailsExportJob
    return AccountSavedDetailsExportJob.objects.get(job_uuid=result["job_id"])


def _job(owner):
    from apps.accounts.saved_details import exports
    return _job_from(exports.create_export(owner.pk, uuid4()))


def create_export(invoke, case, patch):
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        owner = sd_owner(patch)
        freeze(patch, at)
        job = _job_from(invoke(owner.pk, uuid4()))
        assert job.expires_at == at + timedelta(hours=24), (case.name, at)  # elapsed hours, not a local day


def build_export(invoke, case, patch):
    from apps.accounts.saved_details import storage
    patch.setattr(storage, "put_archive", lambda key_, file: file.read())
    end = case.bounds[1]
    for at, state in ((end - EDGE, "ready"), (end, "building")):
        owner = sd_owner(patch)
        job = _job(owner)
        stamp(job, expires_at=end)
        freeze(patch, at)
        invoke(job.pk)
        assert type(job).objects.get(pk=job.pk).state == state, (case.name, at)  # publishing needs expires_at > now
    for started, reclaimed in ((end - timedelta(minutes=15), False), (end - timedelta(minutes=15) - EDGE, True)):
        owner = sd_owner(patch)
        job = _job(owner)
        stamp(job, state="building", started_at=started, expires_at=end + timedelta(days=2))
        first = type(job).objects.get(pk=job.pk).claim_uuid
        freeze(patch, end)
        invoke(job.pk)
        after = type(job).objects.get(pk=job.pk)
        assert (after.claim_uuid != first) is reclaimed, (case.name, started)  # strict: exactly 15 min old is still owned


def own_export(invoke, case, patch):
    from apps.accounts.saved_details.errors import SavedDetailsError
    end = case.bounds[1]
    for at, refused in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        owner = sd_owner(patch)
        job = _job(owner)
        stamp(job, expires_at=end)
        freeze(patch, at)
        if refused:
            with pytest.raises(SavedDetailsError) as error:
                invoke(owner.pk, job.job_uuid)
            assert error.value.status_code == 410, (case.name, at)
        else:
            assert invoke(owner.pk, job.job_uuid).pk == job.pk, (case.name, at)


def prepare_intent(invoke, case, patch):
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        owner = sd_owner(patch)
        freeze(patch, at)
        _pk, result = sd_intent(owner, patch)
        assert result.expires_at == at + timedelta(seconds=60), (case.name, at)


def insert_intent(invoke, case, patch):
    from dataclasses import replace
    from apps.accounts.saved_details.errors import SavedDetailsError
    from apps.accounts.saved_details.models import SavedDetailUpdateIntent
    from tests.accounts.saved_details.test_intents import insert, prepared
    end = case.bounds[1]
    for at, refused in ((end - EDGE, False), (end, True)):
        owner = sd_owner(patch)
        subject, form, result = prepared(owner)
        freeze(patch, at)
        result = replace(result, expires_at=end)
        if refused:
            with pytest.raises(SavedDetailsError):
                insert(owner, subject, form, result, patch)
        else:
            row = SavedDetailUpdateIntent.objects.get(pk=insert(owner, subject, form, result, patch))
            assert row.expires_at == at + timedelta(days=7), (case.name, at)  # elapsed days


def apply_intent(invoke, case, patch):
    from apps.accounts.saved_details.models import SavedDetailUpdateIntent
    end = case.bounds[1]
    for at, state in ((end - EDGE, "applied"), (end, "failed")):
        owner = sd_owner(patch)
        pk, _ = sd_intent(owner, patch)
        stamp(SavedDetailUpdateIntent.objects.get(pk=pk), expires_at=end)
        freeze(patch, at)
        invoke(pk)
        row = SavedDetailUpdateIntent.objects.get(pk=pk)
        assert row.state == state, (case.name, at)
        assert (row.failure_code == "save_intent_expired") is (state == "failed"), (case.name, at)  # inclusive: expires_at <= now


def expire_intents(invoke, case, patch):
    from apps.accounts.saved_details.models import SavedDetailCommandReceipt, SavedDetailUpdateIntent
    end = case.bounds[1]
    for at, state in ((end - EDGE, "pending"), (end, "failed")):
        owner = sd_owner(patch)
        pk, _ = sd_intent(owner, patch)
        stamp(SavedDetailUpdateIntent.objects.get(pk=pk), expires_at=end)
        freeze(patch, at)
        invoke()
        assert SavedDetailUpdateIntent.objects.get(pk=pk).state == state, (case.name, at)
    owner = sd_owner(patch)
    kept, dropped = (fill(SavedDetailCommandReceipt, {type(owner): owner}) for _ in range(2))
    stamp(kept, created_at=end - timedelta(days=30))
    stamp(dropped, created_at=end - timedelta(days=30) - EDGE)
    freeze(patch, end)
    invoke()
    assert SavedDetailCommandReceipt.objects.filter(pk=kept.pk).exists() and not SavedDetailCommandReceipt.objects.filter(pk=dropped.pk).exists(), case.name


def storage_initialize(invoke, case, patch):
    from apps.accounts.saved_details import storage
    patch.setattr(storage, "bucket", lambda: "bucket")
    patch.setattr(storage, "client", lambda public=False, **_more: NS(generate_presigned_post=lambda **k: {"url": "https://s.example.test", "fields": {}}))
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        descriptor = invoke(NS(staging_key="staging/x", size_bytes=10, generation=1))
        assert descriptor.expires_at == at + timedelta(minutes=10), (case.name, at)


def validate_resume(invoke, case, patch):
    from apps.accounts.saved_details import storage
    from apps.accounts.saved_details.errors import SavedDetailsError
    patch.setattr(storage, "verify_resume", lambda asset: (_ for _ in ()).throw(SavedDetailsError("scanner_unavailable", "Retry.", 503)))
    end = case.bounds[1]
    for updated, stolen in ((end - timedelta(minutes=15) + EDGE, False), (end - timedelta(minutes=15), True)):
        owner = sd_owner(patch)
        asset = sd_asset(owner, patch, state="validating", claim_uuid=uuid4())
        stamp(asset, updated_at=updated)
        freeze(patch, end)
        invoke(asset.pk)
        after = type(asset).objects.get(pk=asset.pk)
        assert (after.object_key != asset.object_key) is stolen, (case.name, updated)  # a claim is stolen only once ``updated_at <= now - 15 min``


def retire(invoke, case, patch):
    from apps.accounts.saved_details.models import MemberSavedAsset
    end = case.bounds[1]
    for created, retired in ((end - timedelta(hours=24), True), (end - timedelta(hours=24) + EDGE, False)):
        owner = sd_owner(patch)
        asset = sd_asset(owner, patch, state="ready")
        stamp(asset, created_at=created)
        freeze(patch, end)
        invoke(owner.pk)
        after = MemberSavedAsset.objects.get(pk=asset.pk)
        assert (after.state == "deleting") is retired, (case.name, created)  # inclusive 24 elapsed hours
        assert after.next_cleanup_at == end + timedelta(hours=6), (case.name, created)


def stream_response(invoke, case, patch):
    from apps.accounts.saved_details import downloads
    seen = []
    patch.setattr(downloads, "assert_ready", lambda: None)
    patch.setattr(downloads.storage, "bucket", lambda: "bucket")
    patch.setattr(downloads, "stream_private", lambda **k: seen.append(k["not_after"]) or iter(()))
    at = case.bounds[1]
    freeze(patch, at)
    request = NS(headers={}, method="GET", auth={"exp": int((at + timedelta(seconds=300)).timestamp())})
    for expires_at, expected in ((None, at + timedelta(seconds=120)), (at + timedelta(seconds=45), at + timedelta(seconds=45)), (at + timedelta(days=1), at + timedelta(seconds=120))):
        invoke(request, key="k", version_id="", size=10, mime="application/pdf", filename="f.pdf", authorize=lambda: None, expires_at=expires_at)
        assert seen[-1] == expected, (case.name, expires_at)  # elapsed seconds: the earliest deadline wins
    request.auth = {"exp": int((at + timedelta(seconds=30)).timestamp())}
    invoke(request, key="k", version_id="", size=10, mime="application/pdf", filename="f.pdf", authorize=lambda: None)
    assert seen[-1] == datetime.fromtimestamp(int((at + timedelta(seconds=30)).timestamp()), UTC), case.name


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


_SD = "accounts.saved_details."
CASES = dict((
    _case(_SD + "exports", "create_export", create_export),
    _case(_SD + "exports", "build_export", build_export),
    _case(_SD + "downloads", "own_export", own_export),
    _case(_SD + "intents", "prepare_saved_detail_intent", prepare_intent),
    _case(_SD + "intents", "insert_prepared_locked", insert_intent),
    _case(_SD + "intents", "apply_intent", apply_intent),
    _case(_SD + "lifecycle", "expire_intents_and_receipts", expire_intents),
    _case(_SD + "storage", "initialize", storage_initialize),
    _case(_SD + "assets", "validate_resume", validate_resume),
    _case(_SD + "resume_retirement", "retire_unreferenced_resumes", retire),
    _case(_SD + "downloads", "stream_response", stream_response),
))
DATABASE_CASES = set(CASES) - {key(_SD + "storage", "initialize"), key(_SD + "downloads", "stream_response")}

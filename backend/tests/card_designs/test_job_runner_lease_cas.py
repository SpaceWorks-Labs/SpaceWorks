"""A worker that loses its card job lease cannot retry or finish the job."""
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.card_designs import job_outputs, job_runner, notifications
from apps.card_designs.models import CardJob
from tests.census.races_census_D03 import race
from tests.l3_local.helpers import card_space

pytestmark = pytest.mark.django_db(transaction=True)


def _job(attempts):
    return CardJob.objects.create(
        makerspace=card_space("card-job-lease-cas"), kind=CardJob.Kind.WALLET_UPDATE,
        idempotency_key="lease-cas", targets=[1], total=1, attempts=attempts,
    )


def _audit_actions(job):
    return list(AuditLog.objects.filter(
        makerspace_id=job.makerspace_id, target_type=CardJob._meta.label_lower,
        target_id=str(job.pk), action__startswith="card_job.",
    ).values_list("action", flat=True))


@pytest.fixture
def finish_callbacks(monkeypatch):
    discard, notify = Mock(), Mock()
    monkeypatch.setattr(job_outputs, "discard_parts", discard)
    monkeypatch.setattr(notifications, "job_finished", notify)
    return discard, notify


@pytest.mark.parametrize("attempts", [0, job_runner.MAX_ATTEMPTS - 1], ids=["retry", "finish"])
def test_reclaimed_lease_rejects_stale_failure(attempts, monkeypatch, finish_callbacks):
    job = _job(attempts)
    now = timezone.now()
    first_lease = now + job_runner.LEASE
    clock = Mock(return_value=now)
    monkeypatch.setattr(job_runner, "timezone", SimpleNamespace(now=clock))
    working, reclaimed = Event(), Event()

    def fail_after_takeover(*_args):
        working.set()
        if not reclaimed.wait(timeout=10):
            raise TimeoutError("Second worker did not reclaim the lease")
        raise RuntimeError("Chunk failed after lease takeover")

    monkeypatch.setattr(job_runner, "_do_chunk", fail_after_takeover)

    def worker(index):
        if index == 0:
            return job_runner.run_chunk(job.pk)
        assert working.wait(timeout=10)
        try:
            claimed = CardJob.objects.get(pk=job.pk)
            # An attempt is counted when it starts, so a killed worker still uses one up.
            assert (claimed.state, claimed.lease_until, claimed.attempts) == (
                CardJob.State.RUNNING, first_lease, attempts + 1,
            )
            clock.return_value = first_lease
            return job_runner._claim(job.pk)
        finally:
            reclaimed.set()

    stale_result, new_claim = race(worker)
    assert stale_result is False
    job.refresh_from_db()
    if attempts + 1 >= job_runner.MAX_ATTEMPTS:
        # The last attempt was lost: the reclaim ends the job, and the stale worker adds nothing to that.
        assert new_claim is None
        assert (job.state, job.error_code, job.lease_until, job.attempts) == (
            CardJob.State.FAILED, "worker_lost", None, job_runner.MAX_ATTEMPTS,
        )
        assert _audit_actions(job) == ["card_job.failed"]
        for callback in finish_callbacks:
            callback.assert_called_once_with(job.pk)
        return
    assert new_claim is not None
    assert new_claim.lease_until == first_lease + job_runner.LEASE
    assert (job.state, job.lease_until, job.attempts) == (
        CardJob.State.RUNNING, new_claim.lease_until, attempts + 2,
    )
    assert job.error_code == ""
    assert job.finished_at is None
    assert _audit_actions(job) == []
    for callback in finish_callbacks:
        callback.assert_not_called()


def test_current_lease_can_retry_and_finish_once(monkeypatch, finish_callbacks):
    job = _job(job_runner.MAX_ATTEMPTS - 2)
    monkeypatch.setattr(job_runner, "_do_chunk", Mock(side_effect=RuntimeError("Chunk failed")))

    assert job_runner.run_chunk(job.pk) is True
    job.refresh_from_db()
    assert (job.state, job.lease_until, job.attempts) == (
        CardJob.State.RUNNING, None, job_runner.MAX_ATTEMPTS - 1,
    )
    assert job.error_code == ""
    assert _audit_actions(job) == []

    assert job_runner.run_chunk(job.pk) is False
    job.refresh_from_db()
    assert (job.state, job.error_code, job.lease_until, job.attempts) == (
        CardJob.State.FAILED, "chunk_failed", None, job_runner.MAX_ATTEMPTS,
    )
    assert job.finished_at is not None
    assert job_runner.run_chunk(job.pk) is False
    assert _audit_actions(job) == ["card_job.failed"]
    for callback in finish_callbacks:
        callback.assert_called_once_with(job.pk)


def test_reclaimed_lease_rejects_stale_progress_and_discards_its_part(monkeypatch):
    job = _job(attempts=1)
    existing_part = f"card-jobs/{job.makerspace_id}/{job.pk}/part-00000"
    job.kind = CardJob.Kind.ZIP
    job.targets, job.total, job.done, job.parts = [1, 2, 3, 4], 4, 1, [existing_part]
    job.save(update_fields=["kind", "targets", "total", "done", "parts"])
    clock = Mock(return_value=timezone.now())
    first_lease = clock.return_value + job_runner.LEASE
    monkeypatch.setattr(job_runner, "timezone", SimpleNamespace(now=clock))
    monkeypatch.setattr(job_runner, "requester_can_manage", Mock(return_value=True))
    monkeypatch.setattr(job_runner, "_cards", Mock(return_value=[SimpleNamespace(pk=2)]))
    monkeypatch.setattr(job_outputs, "render_chunk", Mock(return_value=(b"stale part", "application/zip", [])))

    objects = {existing_part: b"previous chunk"}
    monkeypatch.setattr(job_outputs, "put_bytes", lambda key, data, _content_type: objects.__setitem__(key, data))
    discard = Mock(side_effect=objects.pop)
    monkeypatch.setattr(job_outputs, "delete_quietly", discard)
    complete = Mock(wraps=job_runner._complete_or_release)
    monkeypatch.setattr(job_runner, "_complete_or_release", complete)
    stored, reclaimed = Event(), Event()
    do_chunk = job_runner._do_chunk
    stale_parts = []

    def pause_after_upload(claim, kind, batch):
        counts = do_chunk(claim, kind, batch)
        stale_parts.append(claim.parts[-1])
        stored.set()
        if not reclaimed.wait(timeout=10):
            raise TimeoutError("Second worker did not reclaim the lease")
        return counts

    monkeypatch.setattr(job_runner, "_do_chunk", pause_after_upload)

    def worker(index):
        if index == 0:
            return job_runner.run_chunk(job.pk)
        assert stored.wait(timeout=10)
        try:
            clock.return_value = first_lease
            claim = job_runner._claim(job.pk)
            assert claim is not None
            assert (claim.state, claim.lease_until, claim.parts) == (
                CardJob.State.RUNNING, first_lease + job_runner.LEASE, [existing_part],
            )
            new_part = job_outputs.store_part(claim, len(claim.parts), b"new part", "application/zip")
            assert new_part != stale_parts[0]
            claim.done, claim.failed, claim.attempts, claim.parts = 2, 1, 2, [existing_part, new_part]
            claim.save(update_fields=["done", "failed", "attempts", "parts"])
            return claim
        finally:
            reclaimed.set()

    stale_result, new_claim = race(worker)
    assert stale_result is False
    job.refresh_from_db()
    assert (job.state, job.error_code, job.lease_until, job.finished_at) == (
        CardJob.State.RUNNING, "", new_claim.lease_until, None,
    )
    assert (job.done, job.failed, job.attempts, job.parts) == (2, 1, 2, new_claim.parts)
    discard.assert_called_once_with(stale_parts[0])
    assert objects == {existing_part: b"previous chunk", new_claim.parts[-1]: b"new part"}
    complete.assert_not_called()
    assert _audit_actions(job) == []


@pytest.mark.parametrize("direct_result", [False, True], ids=["release", "clear-parts"])
def test_reclaimed_lease_rejects_stale_completion(direct_result, monkeypatch, finish_callbacks):
    job = _job(attempts=0)
    if direct_result:
        job.kind = CardJob.Kind.PHOTO_CLEANUP
        job.done, job.parts = 1, [f"card-jobs/{job.makerspace_id}/{job.pk}/candidate.png"]
        job.save(update_fields=["kind", "done", "parts"])
    else:
        job.targets, job.total = [1, 2], 2
        job.save(update_fields=["targets", "total"])
    monkeypatch.setattr(job_runner, "_switched_on", Mock(return_value=True))
    monkeypatch.setattr(job_runner, "_do_chunk", Mock(return_value=(1, 0)))
    clock = Mock(return_value=timezone.now())
    first_lease = clock.return_value + job_runner.LEASE
    monkeypatch.setattr(job_runner, "timezone", SimpleNamespace(now=clock))
    completing, reclaimed = Event(), Event()
    complete = job_runner._complete_or_release
    finish = Mock(wraps=job_runner._finish)
    monkeypatch.setattr(job_runner, "_finish", finish)

    def pause_before_completion(claim, *args):
        completing.set()
        if not reclaimed.wait(timeout=10):
            raise TimeoutError("Second worker did not reclaim the lease")
        return complete(claim, *args)

    monkeypatch.setattr(job_runner, "_complete_or_release", pause_before_completion)

    def worker(index):
        if index == 0:
            return job_runner.run_chunk(job.pk)
        assert completing.wait(timeout=10)
        try:
            clock.return_value = first_lease
            return job_runner._claim(job.pk)
        finally:
            reclaimed.set()

    stale_result, new_claim = race(worker)
    assert new_claim is not None
    assert new_claim.lease_until == first_lease + job_runner.LEASE
    assert stale_result is False
    job.refresh_from_db()
    assert (job.state, job.error_code, job.lease_until, job.finished_at) == (
        CardJob.State.RUNNING, "", new_claim.lease_until, None,
    )
    # A finished chunk resets the count; the fixed-output job made no chunk, so both claims stay counted.
    attempts = 2 if direct_result else 1
    assert (job.done, job.failed, job.attempts, job.parts, job.result_key) == (1, 0, attempts, new_claim.parts, "")
    finish.assert_not_called()
    assert _audit_actions(job) == []
    for callback in finish_callbacks:
        callback.assert_not_called()


@pytest.mark.parametrize("kind", [CardJob.Kind.PHOTO_CLEANUP, CardJob.Kind.WALLET_ISSUE])
def test_reclaimed_lease_cannot_write_a_fixed_output_key(kind, monkeypatch):
    job = _job(attempts=0)
    job.kind = kind
    job.save(update_fields=["kind"])
    monkeypatch.setattr(job_runner, "_switched_on", Mock(return_value=True))
    build = Mock()
    monkeypatch.setattr(job_runner, "_do_chunk", build)
    clock = Mock(return_value=timezone.now())
    first_lease = clock.return_value + job_runner.LEASE
    monkeypatch.setattr(job_runner, "timezone", SimpleNamespace(now=clock))
    batching, reclaimed = Event(), Event()
    batch = job_runner._batch

    def pause_before_batch(claim, holder):
        batching.set()
        if not reclaimed.wait(timeout=10):
            raise TimeoutError("Second worker did not reclaim the lease")
        return batch(claim, holder)

    monkeypatch.setattr(job_runner, "_batch", pause_before_batch)

    def worker(index):
        if index == 0:
            return job_runner.run_chunk(job.pk)
        assert batching.wait(timeout=10)
        try:
            clock.return_value = first_lease
            return job_runner._claim(job.pk)
        finally:
            reclaimed.set()

    stale_result, new_claim = race(worker)
    assert new_claim is not None
    assert new_claim.lease_until == first_lease + job_runner.LEASE
    assert stale_result is False
    job.refresh_from_db()
    assert (job.state, job.error_code, job.lease_until, job.done, job.failed, job.parts) == (
        CardJob.State.RUNNING, "", new_claim.lease_until, 0, 0, [],
    )
    build.assert_not_called()
    assert _audit_actions(job) == []

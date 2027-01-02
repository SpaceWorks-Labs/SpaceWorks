"""Decision 1132 (d): a space purged mid-chunk must not stop the key-job beat for the other spaces."""
import pytest
from django.core.exceptions import ObjectDoesNotExist

from apps.encryption import rekey_tasks
from apps.encryption.models import KeyRotationJob
from apps.makerspaces.models import Makerspace

pytestmark = pytest.mark.django_db


def _job(slug):
    lab = Makerspace.objects.create(name=slug, slug=slug, enabled_modules=[])
    return KeyRotationJob.objects.create(makerspace=lab, kind=KeyRotationJob.Kind.ROTATION, from_version=1,
                                         to_version=2)


def test_a_job_whose_space_vanished_mid_chunk_is_skipped_and_the_next_job_still_runs(monkeypatch):
    gone, alive = _job("purged-mid-chunk"), _job("still-here")
    ran = []

    def fake_advance(job, budget=rekey_tasks.BATCH):
        if job.pk == gone.pk:
            KeyRotationJob.objects.filter(pk=gone.pk).delete()  # the row a purge cascades away
            raise ObjectDoesNotExist("space purged")
        ran.append(job.pk)
        return False

    monkeypatch.setattr(rekey_tasks, "advance", fake_advance)
    assert rekey_tasks.advance_running() == 1  # only the surviving job still has work
    assert ran == [alive.pk]
    assert not KeyRotationJob.objects.filter(pk=gone.pk).exists()


def test_a_real_chunk_failure_is_still_counted_and_retried(monkeypatch):
    job = _job("flaky-chunk")

    def broken(job, budget=rekey_tasks.BATCH):
        raise RuntimeError("storage hiccup")

    monkeypatch.setattr(rekey_tasks, "advance", broken)
    assert rekey_tasks.advance_running() == 1
    job.refresh_from_db()
    assert job.attempts == 1 and job.status == KeyRotationJob.Status.RUNNING

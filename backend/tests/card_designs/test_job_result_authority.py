from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.audit.models import AuditLog
from apps.card_designs import job_runner, jobs
from apps.card_designs.models import CardJob
from apps.makerspaces.models import MakerspaceMembership
from tests.card_designs.flow_cd_world import ABSENT, pair, rich_world, send
from tests.l3_local.helpers import manager

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("scope,subject", [
    ("member_cards", None), ("staff_cards", None), ("id_programme", "prog"), ("event", "event"),
])
def test_revoked_requester_loses_job_and_worker_cancels(scope, subject, monkeypatch):
    w = rich_world("job-auth")
    if scope == "event":
        w.event.status = "published"
        w.event.save(update_fields=["status"])
    job = w.job
    job.scope, job.scope_id, job.kind = scope, getattr(getattr(w, subject, None), "pk", None) if subject else None, "email"
    job.state, job.result_key = "succeeded", "private/test-result"
    job.result_expires_at = timezone.now() + timedelta(days=1)
    job.save()
    signer = Mock(return_value="https://storage.example.test/signed")
    monkeypatch.setattr("apps.card_designs.storage.signed_url", signer)
    assert pair(send(w.sm, "admin-card-job-result", {"pk": job.pk}, method="get")) == (200, None)
    MakerspaceMembership.staff_tracks.filter(makerspace=w.space, user=w.sm).update(status="revoked")
    missing = send(w.sm, "admin-card-job-result", {"pk": ABSENT}, method="get")
    refused = send(w.sm, "admin-card-job-result", {"pk": job.pk}, method="get")
    assert pair(refused) == (404, "not_found")
    assert refused.json() == missing.json()
    with pytest.raises(NotFound) as exc:
        jobs.result_link(w.sm, job)
    assert (exc.value.status_code, exc.value.get_codes()) == (404, "not_found")
    signer.assert_called_once()

    job.state, job.targets, job.total = "queued", [w.mc.pk], 1
    job.save()
    work = Mock()
    monkeypatch.setattr(job_runner, "_do_chunk", work)
    assert job_runner.run_chunk(job.pk) is False
    job.refresh_from_db()
    assert (job.state, job.error_code, job.done, job.lease_until) == ("cancelled", "requester_revoked", 0, None)
    work.assert_not_called()
    assert AuditLog.objects.get(action="card_job.cancelled", target_id=str(job.pk)).meta["error"] == "requester_revoked"


def test_inactive_requester_cannot_open_result_or_reuse_another_managers_job():
    w = rich_world("job-inactive")
    peer = manager(w.space, "peer")
    args = {"makerspace_id": w.space.pk}
    first = send(w.sm, "admin-member-card-jobs", args, {"kind": "email"})
    second = send(peer, "admin-member-card-jobs", args, {"kind": "email"})
    assert pair(first) == pair(second) == (201, None)
    assert first.json()["id"] != second.json()["id"]
    job = CardJob.objects.get(pk=first.json()["id"])
    type(w.sm).objects.filter(pk=w.sm.pk).update(is_active=False)
    with pytest.raises(NotFound) as exc:
        jobs.result_link(w.sm, job)
    assert (exc.value.status_code, exc.value.get_codes()) == (404, "not_found")


def test_final_storage_failure_retries_without_losing_parts(monkeypatch):
    w = rich_world("job-assembly")
    job = w.job
    job.parts = ["private/part"]
    job.total = job.done = 1
    job.save()
    from apps.evidence.storage import StorageUnavailable
    assemble = Mock(side_effect=StorageUnavailable)
    monkeypatch.setattr("apps.card_designs.job_outputs.assemble", assemble)
    assert job_runner.run_chunk(job.pk) is True
    job.refresh_from_db()
    assert (job.state, job.attempts, job.lease_until, job.parts) == ("running", 1, None, ["private/part"])
    assemble.side_effect = None
    assemble.return_value = ("private/result", 17, "application/pdf")
    assert job_runner.run_chunk(job.pk) is False
    job.refresh_from_db()
    assert (job.state, job.result_key) == ("succeeded", "private/result")

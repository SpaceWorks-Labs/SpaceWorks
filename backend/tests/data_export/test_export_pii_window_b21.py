"""B21 F1: a space export needs the superadmin's open personal-data window at every step."""

from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate

from apps.accounts import pii_access
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.data_export import pii_window, services, storage, views
from apps.data_export.models import DataExportJob
from apps.makerspaces.models import Makerspace

REASON = "Checking an export the space asked about"


# --- no database: every entry point asks the shared check -------------------------------------------

@pytest.fixture
def closed(monkeypatch):
    """A platform superadmin without a window on space 7."""
    refusals = []
    monkeypatch.setattr("apps.accounts.pii_presentation.pii_visible", lambda *_a, **_k: False)
    monkeypatch.setattr(pii_window, "pii_visible", lambda *_a, **_k: False)
    monkeypatch.setattr(pii_window, "record_refusal",
                        lambda actor, space, stage, target=None, code="": refusals.append(stage))
    return refusals


def _call(view, method, closed_job=None, **kwargs):
    request = getattr(APIRequestFactory(), method)("/x", {}, format="json")
    actor = User(pk=1, username="root", is_superuser=True)
    force_authenticate(request, actor)
    return view.as_view(permission_classes=(), throttle_classes=())(request, makerspace_id=7, **kwargs)


def test_list_detail_request_and_link_refuse_without_a_window(closed, monkeypatch):
    space, job = SimpleNamespace(pk=7), SimpleNamespace(pk="j", fidelity="REDACTED")
    monkeypatch.setattr(views, "_authorized_makerspace", lambda *_a: space)
    monkeypatch.setattr(views, "_staff_jobs", Mock())
    monkeypatch.setattr(views, "get_object_or_404", lambda *_a, **_k: job)
    monkeypatch.setattr(views.DataExportListCreateView, "get_throttles", lambda self: [])
    created, issued = Mock(), Mock()
    monkeypatch.setattr(services, "create_export_job", created)
    monkeypatch.setattr(services, "issue_download_token", issued)
    answers = [_call(views.DataExportListCreateView, "get"), _call(views.DataExportListCreateView, "post"),
               _call(views.DataExportDetailView, "get", job_id="j"),
               _call(views.DataExportDownloadUrlView, "post", job_id="j")]
    assert [(row.status_code, str(row.data["code"])) for row in answers] == [(403, "pii_access_required")] * 4
    created.assert_not_called(), issued.assert_not_called()
    assert closed == ["request", "download_url"]


def test_the_worker_stops_before_it_reads_or_stores_anything(closed, monkeypatch):
    job = SimpleNamespace(pk="j", requested_by=object(), makerspace_id=7, object_key="k", fidelity="REDACTED")
    build, upload, fail = Mock(), Mock(), Mock()
    monkeypatch.setattr(services, "DataExportJob", Mock(FailureCode=DataExportJob.FailureCode))
    monkeypatch.setattr(services, "_claim_job", lambda _id: job)
    monkeypatch.setattr(services, "build_archive", build)
    monkeypatch.setattr(storage, "upload_archive", upload)
    monkeypatch.setattr(services, "_fail_job", fail)
    services.run_export_job("j")
    build.assert_not_called(), upload.assert_not_called()
    assert fail.call_args.args[1] == "pii_access_required"


def test_a_link_stops_working_when_the_window_closes(closed, monkeypatch):
    monkeypatch.setattr("apps.operations.cloud_jobs.authority.allowed", lambda *_a: True)
    monkeypatch.setattr(pii_window, "_limited", lambda *_a: False)
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.http_boundary_tenant_write", lambda _id: nullcontext())
    job = SimpleNamespace(download_issued_to=object(), makerspace_id=7, makerspace=object(), fidelity="REDACTED")
    assert pii_window.download_refused(job) is True and closed == ["download"]
    job.fidelity = "PORTABLE"
    assert pii_window.download_refused(job) is False


def test_a_link_stops_working_when_its_holder_loses_the_role(monkeypatch):
    """r2 F8: `pii_visible` limits only a superadmin, so it says yes to somebody who no longer is one."""
    codes = []
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.http_boundary_tenant_write", lambda _id: nullcontext())
    monkeypatch.setattr("apps.operations.cloud_jobs.authority.allowed", lambda *_a: False)
    monkeypatch.setattr(pii_window, "pii_visible", lambda *_a, **_k: True)
    monkeypatch.setattr(pii_window, "record_refusal", lambda *_a, code="", **_k: codes.append(code))
    job = SimpleNamespace(download_issued_to=object(), makerspace_id=7, makerspace=object(), fidelity="REDACTED")
    assert pii_window.download_refused(job) is True and codes == ["requester_authority_changed"]


# --- PostgreSQL ---------------------------------------------------------------------------------------

def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def world(db, monkeypatch):
    space = Makerspace.objects.create(name="Window", slug="export-window")
    root = User.objects.create_superuser("window-root", email="root@window.test", password="x" * 20)
    monkeypatch.setattr(storage, "delete_object", lambda _key: True)
    return space, root


@pytest.mark.django_db(transaction=True)
def test_superadmin_needs_a_window_and_the_refusal_is_audited(world, monkeypatch):
    space, root = world
    url = reverse("data-export-list-create", kwargs={"makerspace_id": space.pk})
    monkeypatch.setattr(views, "dispatch", lambda *_a: None)
    refused = _client(root).post(url, {}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (403, "pii_access_required")
    assert not DataExportJob.objects.exists()
    assert AuditLog.objects.get(action="data_export.refused").meta["stage"] == "request"
    pii_access.open_grant(root, space, REASON)
    assert _client(User.objects.get(pk=root.pk)).post(url, {}, format="json").status_code == 201


@pytest.mark.django_db(transaction=True)
def test_a_window_that_closed_while_queued_fails_the_job_without_a_file(world, monkeypatch):
    space, root = world
    job = services.create_export_job(root, space)
    monkeypatch.setattr(storage, "upload_archive", Mock(side_effect=AssertionError("stored a refused export")))
    result = services.run_export_job(job.pk)
    assert (result.status, result.failure_code, result.accounted_size_bytes) == ("failed", "pii_access_required", 0)
    assert AuditLog.objects.get(action="data_export.failed").meta["failure_code"] == "pii_access_required"


@pytest.mark.django_db(transaction=True)
def test_an_issued_link_is_refused_and_audited_after_the_window_closes(world, monkeypatch):
    space, root = world
    grant = pii_access.open_grant(root, space, REASON)
    job = DataExportJob.objects.create(makerspace=space, requested_by=root, fidelity="REDACTED", status="available",
                                       object_key="data-exports/w.zip", expires_at=timezone.now() + timedelta(days=1))
    raw, _ = services.issue_download_token(job, root)
    pii_access.close_grant(root, grant)
    monkeypatch.setattr(storage, "open_archive", Mock(side_effect=AssertionError("opened a refused export")))
    answer = APIClient().get(reverse("data-export-download", kwargs={"job_id": job.pk, "token": raw}))
    assert answer.status_code == 404
    assert AuditLog.objects.get(action="data_export.refused").meta["stage"] == "download"


@pytest.mark.django_db(transaction=True)
def test_an_issued_link_is_refused_after_the_role_is_taken_away(world, monkeypatch):
    space, root = world
    pii_access.open_grant(root, space, REASON)
    job = DataExportJob.objects.create(makerspace=space, requested_by=root, fidelity="REDACTED", status="available",
                                       object_key="data-exports/r.zip", expires_at=timezone.now() + timedelta(days=1))
    raw, _ = services.issue_download_token(job, root)
    # A platform account that loses the role becomes an ordinary account: the database allows no half state.
    User.objects.filter(pk=root.pk).update(account_kind="member", is_superuser=False, is_staff=False,
                                           role=User.Role.REQUESTER)
    monkeypatch.setattr(storage, "open_archive", Mock(side_effect=AssertionError("opened a refused export")))
    answer = APIClient().get(reverse("data-export-download", kwargs={"job_id": job.pk, "token": raw}))
    assert answer.status_code == 404
    assert AuditLog.objects.get(action="data_export.refused").meta["code"] == "requester_authority_changed"

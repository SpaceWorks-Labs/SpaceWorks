"""unit-scope-4 F1 (decision 2240): an export of the whole space needs a whole-space role, at every step."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.data_export import pii_window, services, storage, views
from apps.data_export.models import DataExportJob
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space
from tests.unit_scope_helpers import confine, refused, units


# --- no database -------------------------------------------------------------------------------------

@pytest.fixture
def limited(monkeypatch):
    """Only `limited` is confined to a unit; both people pass the personal-data window (they are staff)."""
    person = object()
    monkeypatch.setattr(pii_window, "is_narrowed", lambda user, _space, _action: user is person)
    monkeypatch.setattr(pii_window, "pii_visible", lambda *_a, **_k: True)
    return person


def test_the_worker_stops_when_the_requester_was_limited_meanwhile(limited, monkeypatch):
    job = SimpleNamespace(pk="j", requested_by=limited, makerspace_id=7, object_key="k", fidelity="REDACTED")
    build, fail = Mock(side_effect=RuntimeError("not reached")), Mock()
    monkeypatch.setattr(services, "DataExportJob", Mock(FailureCode=DataExportJob.FailureCode))
    monkeypatch.setattr(services, "_claim_job", lambda _id: job)
    monkeypatch.setattr(services, "build_archive", build)
    monkeypatch.setattr(services, "_fail_job", fail)
    services.run_export_job("j")
    build.assert_not_called()
    assert "limited to one part of the space" in fail.call_args.args[2]
    job.requested_by = object()
    services.run_export_job("j")
    build.assert_called_once()


def test_an_issued_link_stops_when_its_holder_was_limited(limited, monkeypatch):
    refusals = []
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.http_boundary_tenant_write", lambda _id: nullcontext())
    monkeypatch.setattr("apps.operations.cloud_jobs.authority.allowed", lambda *_a: True)
    monkeypatch.setattr("apps.operations.cloud_jobs.authority.allowed", lambda *_args: True)
    monkeypatch.setattr(pii_window, "record_refusal",
                        lambda actor, space, stage, target=None, code="": refusals.append((stage, code)))
    job = SimpleNamespace(download_issued_to=limited, makerspace_id=7, makerspace=object(), fidelity="REDACTED")
    assert pii_window.download_refused(job) is True and refusals == [("download", "unit_scope_forbids")]
    job.download_issued_to = object()
    assert pii_window.download_refused(job) is False


def test_every_route_asks_for_a_whole_space_role(monkeypatch):
    asked = []

    def refuse(actor, space_id, action):
        asked.append((space_id, str(action)))
        raise PermissionDenied()

    monkeypatch.setattr(views, "get_object_or_404", lambda *_a, **_k: SimpleNamespace(pk=7))
    monkeypatch.setattr(views, "require_action", lambda *_a: None)
    monkeypatch.setattr(views.rbac, "can", lambda *_a: True)
    monkeypatch.setattr(views, "require_space_wide", refuse)
    with pytest.raises(PermissionDenied):
        views._authorized_makerspace(object(), 7)
    assert asked == [(7, str(views.rbac.Action.MANAGE_MAKERSPACE))]


# --- PostgreSQL ----------------------------------------------------------------------------------------

@pytest.mark.django_db(transaction=True)
def test_a_limited_manager_gets_no_export_and_the_whole_space_manager_still_does(monkeypatch):
    monkeypatch.setattr(views, "dispatch", lambda *_a: None)
    space = make_space("unit-export")
    boss, lead = staff_account(space, "export-boss"), staff_account(space, "export-lead")
    job = DataExportJob.objects.create(makerspace=space, requested_by=boss, fidelity="REDACTED", status="available",
                                       object_key="data-exports/u.zip", expires_at=timezone.now() + timedelta(days=1))
    listing = reverse("data-export-list-create", kwargs={"makerspace_id": space.pk})
    keys = {"makerspace_id": space.pk, "job_id": job.pk}
    detail, link = reverse("data-export-detail", kwargs=keys), reverse("data-export-download-url", kwargs=keys)
    api = authenticated_client(lead)
    assert api.get(listing).status_code == 200  # a space without unit limits works as before

    confine(space, lead, units(space)[0])
    answers = [api.get(listing), api.post(listing, {}, format="json"), api.get(detail), api.post(link)]
    assert all(refused(row) for row in answers), [row.content for row in answers]
    assert DataExportJob.objects.filter(requested_by=lead).count() == 0
    whole = authenticated_client(boss)
    assert whole.get(listing).status_code == whole.get(detail).status_code == 200
    assert whole.post(link).status_code == 200 and whole.post(listing, {}, format="json").status_code == 201


@pytest.mark.django_db(transaction=True)
def test_a_limit_set_after_the_link_was_issued_stops_the_download(monkeypatch):
    space = make_space("unit-export-late")
    lead = staff_account(space, "export-late")
    job = DataExportJob.objects.create(makerspace=space, requested_by=lead, fidelity="REDACTED", status="available",
                                       object_key="data-exports/l.zip", expires_at=timezone.now() + timedelta(days=1))
    raw, _ = services.issue_download_token(job, lead)
    confine(space, lead, units(space)[0])
    monkeypatch.setattr(storage, "open_archive", Mock(side_effect=AssertionError("opened a refused export")))
    url = reverse("data-export-download", kwargs={"job_id": job.pk, "token": raw})
    assert APIClient().get(url).status_code == 404

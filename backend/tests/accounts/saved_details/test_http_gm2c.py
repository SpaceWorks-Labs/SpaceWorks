"""GAP-MEMBER2C (decisions 1169, 1174): the saved-details routes over HTTP, live, closed and with a foreign row.

The existing suites drive the service functions; these drive the views, with real rows:

* a detail is saved, deleted and saved again by version; a stale version after the delete is exactly 409 `stale_version`;
  another person's row of the same field never moves;
* a foreign résumé asset answers complete and delete exactly like an unknown id (404 `not_found`, same body);
* a résumé is created, completed and deleted; completing twice is 409 `asset_not_ready`;
* the prefill route returns the frozen bootstrap response; the export route creates one job and refuses a second (409);
* CLOSED: an owner whose account is restricted is refused exactly 403 `permission_denied` on every one of these routes
  and nothing is written.
"""
import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User
from apps.accounts.saved_details import prefill as prefill_module, storage, views
from apps.accounts.saved_details.models import (AccountSavedDetailsExportJob, MemberSavedAsset, MemberSavedDetail)
from apps.makerspaces.private_upload_transport import UploadDescriptor

pytestmark = pytest.mark.django_db(transaction=True)
FIXTURE = Path(__file__).parents[2] / "events/programme/contracts/fixtures/public-url-bootstrap-v4.json"
factory = APIRequestFactory()


@pytest.fixture(autouse=True)
def _upload(monkeypatch):
    monkeypatch.setattr(storage, "initialize", lambda asset: UploadDescriptor(
        method="POST", url="https://storage.example/upload", fields={"key": asset.staging_key},
        expires_at=timezone.now() + timedelta(minutes=10), generation=asset.generation))


def call(user, view, method, body=None, key=None, **kwargs):
    headers = {}
    key = key or (body or {}).get("operation_id")
    if key:
        headers["HTTP_IDEMPOTENCY_KEY"] = str(key)
    request = getattr(factory, method)("/", body, format="json", **headers) if body is not None else getattr(factory, method)("/", **headers)
    force_authenticate(request, user=user)
    return view.as_view()(request, **kwargs)


def op(**body):
    return {"operation_id": str(uuid4()), **body}


def put(user, key, version, value="Maker College"):
    return call(user, views.DetailView, "put", op(expected_version=version, value=value, save_consent=True), field_key=key)


def delete(user, key, version):
    return call(user, views.DetailView, "delete", op(expected_version=version), field_key=key)


def new_asset(user):
    return call(user, views.ResumeCreateView, "post", dict(filename="resume.pdf", mime="application/pdf", bytes=10), key=uuid4())


def test_a_detail_is_saved_deleted_and_saved_again_by_version_and_a_stale_version_is_409(owner):
    other = User.objects.create_user(username=f"vault-other-{uuid4().hex}")
    assert put(other, "institution", 0, "Other College").status_code == 200
    assert put(owner, "institution", 0).data["version"] == 1
    gone = delete(owner, "institution", 1)
    assert (gone.status_code, gone.data["version"]) == (200, 2)
    stale_put, stale_delete = put(owner, "institution", 0), delete(owner, "institution", 1)
    for refused in (stale_put, stale_delete):
        assert (refused.status_code, refused.data["code"]) == (409, "stale_version")
    assert put(owner, "institution", 2).data["version"] == 3
    theirs = MemberSavedDetail.objects.get(user=other, field_key="institution")
    assert (theirs.version, theirs.deleted_at) == (1, None)


def test_a_resume_is_created_completed_and_deleted_and_a_second_complete_is_409(owner):
    created = new_asset(owner)
    assert created.status_code == 201 and created.data["state"] == "uploading"
    pk = created.data["asset_id"]
    body = op(expected_version=1, generation=1)
    assert call(owner, views.ResumeCompleteView, "post", body, asset_id=pk).status_code == 202
    again = call(owner, views.ResumeCompleteView, "post", op(expected_version=2, generation=1), asset_id=pk)
    assert (again.status_code, again.data["code"]) == (409, "asset_not_ready")
    MemberSavedAsset.objects.filter(pk=pk).update(state="ready")
    version = MemberSavedAsset.objects.get(pk=pk).version
    gone = call(owner, views.ResumeDetailView, "delete", op(expected_version=version), asset_id=pk)
    assert (gone.status_code, gone.data["state"]) == (200, "deleting")
    stale = call(owner, views.ResumeDetailView, "delete", op(expected_version=version), asset_id=pk)
    assert (stale.status_code, stale.data["code"]) == (409, "stale_version")


def test_a_foreign_resume_answers_complete_and_delete_exactly_like_an_unknown_one(owner):
    other = User.objects.create_user(username=f"vault-foreign-{uuid4().hex}")
    foreign = new_asset(other).data["asset_id"]
    for view, method, body in ((views.ResumeCompleteView, "post", dict(expected_version=1, generation=1)),
                               (views.ResumeDetailView, "delete", dict(expected_version=1))):
        theirs = call(owner, view, method, op(**body), asset_id=foreign)
        unknown = call(owner, view, method, op(**body), asset_id=foreign + 1000)
        assert (theirs.status_code, theirs.data) == (unknown.status_code, unknown.data) == (404, unknown.data)
        assert unknown.data["code"] == "not_found"
    assert MemberSavedAsset.objects.get(pk=foreign).state == "uploading"


def test_prefill_returns_the_frozen_bootstrap_response_and_export_creates_one_job_and_refuses_a_second(owner, monkeypatch):
    fixture = json.loads(FIXTURE.read_text())
    context = prefill_module.PrefillContext(
        owner_id=owner.pk, event_id=42, subject_kind="application", form_id="hackathon-application", form_revision=3,
        event_date_revision=7, as_of_date=date(2026, 12, 1),
        questions=tuple(fixture["context"]["application_form"]["questions"]))
    monkeypatch.setattr(prefill_module, "_provider", SimpleNamespace(resolve=lambda **_: context))
    filled = call(owner, views.PrefillView, "post", fixture["prefill_request"])
    assert (filled.status_code, filled.data) == (200, fixture["prefill_response"])
    first = call(owner, views.ExportCreateView, "post", {}, key=uuid4())
    assert (first.status_code, first.data["state"]) == (202, "queued")
    second = call(owner, views.ExportCreateView, "post", {}, key=uuid4())
    assert (second.status_code, second.data["code"]) == (409, "export_pending")
    assert AccountSavedDetailsExportJob.objects.filter(user=owner).count() == 1


def test_a_restricted_owner_is_refused_403_on_every_saved_details_write_and_nothing_is_written(owner, monkeypatch):
    fixture = json.loads(FIXTURE.read_text())
    mine = new_asset(owner).data["asset_id"]
    User.objects.filter(pk=owner.pk).update(access_status=User.AccessStatus.RESTRICTED)
    owner.refresh_from_db()
    attempts = (
        put(owner, "institution", 0),
        delete(owner, "institution", 0),
        call(owner, views.PrefillView, "post", fixture["prefill_request"]),
        call(owner, views.ResumeCreateView, "post", dict(filename="resume.pdf", mime="application/pdf", bytes=10), key=uuid4()),
        call(owner, views.ResumeCompleteView, "post", op(expected_version=1, generation=1), asset_id=mine),
        call(owner, views.ResumeDetailView, "delete", op(expected_version=1), asset_id=mine),
        call(owner, views.ExportCreateView, "post", {}, key=uuid4()),
    )
    for refused in attempts:
        assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    assert not MemberSavedDetail.objects.filter(user=owner).exists()
    assert not AccountSavedDetailsExportJob.objects.filter(user=owner).exists()
    assert MemberSavedAsset.objects.get(pk=mine).state == "uploading"
    assert MemberSavedAsset.objects.filter(user=owner).count() == 1

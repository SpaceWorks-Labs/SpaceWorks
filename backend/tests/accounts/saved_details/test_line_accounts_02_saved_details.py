from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from apps.accounts.saved_details import lifecycle, storage, tasks, urls
from apps.accounts.saved_details.models import (
    AccountSavedDetailsExportJob,
    MemberSavedAsset,
    SavedDetailsObjectCleanup,
)
from apps.makerspaces.private_upload_transport import ObjectLocator


@pytest.mark.parametrize(
    ("view", "method"),
    [
        (pattern.callback.cls, method)
        for pattern in urls.urlpatterns
        for method in ("get", "post", "put", "delete")
        if hasattr(pattern.callback.cls, method)
    ],
)
def test_saved_details_openapi_summary(view, method):
    schema = getattr(view, method).kwargs["schema"]()
    schema.method = method.upper()
    schema.view = view()
    schema.view.request = schema.view.initialize_request(APIRequestFactory().generic(schema.method, "/"))
    schema.view.kwargs = {}
    assert schema.get_summary()


def test_saved_details_reader_uses_requested_timeout(monkeypatch):
    client = Mock()
    client.get_object.return_value = {"Body": BytesIO(b"xy")}
    factory = Mock(return_value=client)
    monkeypatch.setattr(storage, "client", factory)

    locator = ObjectLocator(bucket="private", key="owned.pdf", version_id="verified")
    assert storage.read_range(locator, start=2, length=2, timeout_seconds=1) == b"xy"
    factory.assert_called_once_with(timeout_seconds=1)
    client.get_object.assert_called_once_with(
        Bucket="private", Key="owned.pdf", Range="bytes=2-3", VersionId="verified",
    )


@pytest.mark.django_db
def test_worker_skips_fresh_claims_before_taking_its_batch(owner, monkeypatch):
    now = timezone.now()
    for _ in range(25):
        key = str(uuid4())
        MemberSavedAsset.objects.create(
            user=owner, size_bytes=1, state="validating", claim_uuid=uuid4(),
            object_key=key, staging_key=f"stage/{key}", verification_key=f"verify/{key}",
        )
    expected = MemberSavedAsset.objects.create(
        user=owner, size_bytes=1, state="validating",
        object_key="pending", staging_key="stage/pending", verification_key="verify/pending",
    )
    for _ in range(10):
        AccountSavedDetailsExportJob.objects.create(
            user=owner, state="building", claim_uuid=uuid4(), started_at=now,
            object_key=f"claimed/{uuid4()}", expires_at=now + timedelta(hours=1),
        )
    queued = AccountSavedDetailsExportJob.objects.create(
        user=owner, object_key="queued", expires_at=now + timedelta(hours=1),
    )
    validate, build = Mock(), Mock()
    monkeypatch.setattr(tasks, "validate_resume", validate)
    monkeypatch.setattr(tasks, "build_export", build)
    monkeypatch.setattr(tasks, "retire_unreferenced_resumes", Mock())

    tasks.process_saved_details.run()

    validate.assert_called_once_with(expected.pk)
    build.assert_called_once_with(queued.pk)


@pytest.mark.django_db
def test_worker_orders_cleanup_by_due_time_before_taking_its_batch(monkeypatch):
    now = timezone.now()
    for _ in range(100):
        SavedDetailsObjectCleanup.objects.create(next_attempt_at=now - timedelta(minutes=1))
    oldest = SavedDetailsObjectCleanup.objects.create(next_attempt_at=now - timedelta(hours=6))
    cleanup = Mock()
    monkeypatch.setattr(tasks, "run_object_cleanup", cleanup)

    tasks.process_saved_details.run()

    assert cleanup.call_count == 100
    assert cleanup.call_args_list[0].args == (oldest.pk,)


@pytest.mark.django_db
def test_expiry_continues_when_an_export_disappears_after_discovery(owner, monkeypatch):
    job = AccountSavedDetailsExportJob.objects.create(
        user=owner, object_key="expire-me", expires_at=timezone.now() - timedelta(seconds=1),
    )
    vanished = SimpleNamespace(pk=0, user_id=owner.pk)
    page = Mock(return_value=iter((vanished, job)))
    monkeypatch.setattr(lifecycle.bounded, "page", page)
    lifecycle.expire_exports()

    job.refresh_from_db()
    assert job.state == "expired"
    assert SavedDetailsObjectCleanup.objects.get().object_keys == ["expire-me"]
    assert page.call_args.args[1] == "saved_details_expired_exports"

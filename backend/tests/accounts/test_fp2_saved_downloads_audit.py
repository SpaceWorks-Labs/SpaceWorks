from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User
from apps.accounts.saved_details import downloads, views
from apps.accounts.saved_details.models import AccountSavedDetailsExportJob, MemberSavedAsset
from apps.audit.models import AuditLog
from apps.encryption.account_services import prepare_account_key

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(params=["resume", "export"])
def private_download(request, settings, monkeypatch):
    settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
    settings.ACCOUNT_PII_KEY_BROKER = "local"
    settings.ACCOUNT_PII_MASTER_KEY = Fernet.generate_key().decode()
    settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""
    settings.PII_ENCRYPTION_ENABLED = False
    owner = User.objects.create_user(username="fp2-vault-owner")
    other = User.objects.create_user(username="fp2-vault-other")
    for user in (owner, other):
        prepare_account_key(user.pk)
    payload = b"private download"
    monkeypatch.setattr(downloads.storage, "read_range", lambda locator, *, start, length, timeout_seconds:
                        payload[start:start + length])
    if request.param == "resume":
        target = MemberSavedAsset.objects.create(
            user=owner, object_key="account/resume.pdf", staging_key="staging/resume.pdf",
            verification_key="verification/resume.pdf", size_bytes=len(payload), state="ready",
            scan_status="clean", sha256="a" * 64, final_version_id="verified-version",
        )
        view = views.ResumeDownloadView.as_view()
        kwargs = {"asset_id": target.pk}
        action = "account.saved_resume_downloaded"
    else:
        target = AccountSavedDetailsExportJob.objects.create(
            user=owner, object_key="account/saved-details.zip", size_bytes=len(payload), state="ready",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        view = views.ExportDownloadView.as_view()
        kwargs = {"job_uuid": target.job_uuid}
        action = "account.saved_details_export_downloaded"

    def send(user, method="GET", **headers):
        call = APIRequestFactory().generic(method, "/download/", **headers)
        force_authenticate(call, user=user)
        return view(call, **kwargs)

    return send, owner, other, target, action, payload


@pytest.mark.parametrize(("headers", "status", "slice_end"), [({}, 200, None), ({"HTTP_RANGE": "bytes=0-3"}, 206, 4)])
def test_authorized_saved_download_records_one_private_audit(private_download, headers, status, slice_end):
    send, owner, _, target, action, payload = private_download
    response = send(owner, **headers)
    assert response.status_code == status
    assert b"".join(response.streaming_content) == payload[:slice_end]
    response.close()
    entry = AuditLog.objects.get(action=action)
    assert (entry.actor_id, entry.makerspace_id) == (owner.pk, None)
    assert (entry.target_type, entry.target_id) == (target._meta.label_lower, str(target.pk))
    assert entry.meta == {}


def test_head_and_refused_saved_downloads_do_not_record_audit(private_download):
    send, owner, other, _, action, _ = private_download
    head = send(owner, method="HEAD")
    assert head.status_code == 200
    assert list(head.streaming_content) == []
    head.close()
    invalid_range = send(owner, HTTP_RANGE="bytes=999-")
    assert (invalid_range.status_code, invalid_range.data["code"]) == (416, "invalid_range")
    foreign = send(other)
    assert (foreign.status_code, foreign.data["code"]) == (404, "not_found")
    assert not AuditLog.objects.filter(action=action).exists()

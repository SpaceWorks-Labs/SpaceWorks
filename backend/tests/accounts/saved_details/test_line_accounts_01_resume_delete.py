from uuid import uuid4

import pytest

from apps.accounts.saved_details import assets
from apps.accounts.saved_details.models import MemberSavedAsset, SavedDetailsObjectCleanup
from apps.accounts.saved_details.workflow import change_detail


@pytest.mark.django_db(transaction=True)
def test_delete_resume_after_removing_its_saved_detail(owner):
    asset = MemberSavedAsset.objects.create(
        user=owner, object_key="account/resume.pdf", staging_key="staging/account/resume.pdf",
        verification_key="verification/account/resume.pdf", size_bytes=10, state="ready", sha256="a" * 64,
    )
    change_detail(owner.pk, "resume", {"operation_id": uuid4(), "expected_version": 0,
                  "value": {"asset_id": asset.pk, "sha256": asset.sha256}, "save_consent": True})
    change_detail(owner.pk, "resume", {"operation_id": uuid4(), "expected_version": 1}, delete=True)
    body = {"operation_id": uuid4(), "expected_version": asset.version}

    assert assets.delete_resume(owner.pk, asset.pk, body) == {"asset_id": asset.pk, "state": "deleting"}
    asset.refresh_from_db()
    assert asset.state == "deleting"
    assert asset.version == body["expected_version"] + 1
    assert SavedDetailsObjectCleanup.objects.filter(object_keys__contains=[asset.object_key]).count() == 1

import pytest
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.evidence import storage
from apps.makerspaces import application_files
from apps.makerspaces.models import MembershipApplicationFile
from tests.makerspaces.test_application_files_989 import png, stage, store, upload, world  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_pending_application_file_limit_is_rechecked_at_completion(store, monkeypatch):
    space, _, applicant = world()
    monkeypatch.setattr(application_files, "MAX_PENDING", 1)
    question, args = stage(store, applicant, space, png())
    upload(store, applicant, space)

    with pytest.raises(ValidationError) as refusal:
        application_files.complete(applicant, space, question, **args)

    assert refusal.value.status_code == 400
    assert refusal.value.detail["code"] == "application_file_limit"
    assert MembershipApplicationFile.objects.filter(owner=applicant).count() == 1


def test_application_complete_can_retry_after_rollback(store):
    space, _, applicant = world()
    data = png()
    question, args = stage(store, applicant, space, data)
    key = f"application-files/{space.pk}/{args['file_key']}"
    staged = storage.staging_key(key)

    with transaction.atomic():
        application_files.complete(applicant, space, question, **args)
        transaction.set_rollback(True)

    assert not MembershipApplicationFile.objects.filter(object_key=key).exists()
    assert store.objects[staged] == data
    payload = application_files.complete(applicant, space, question, **args)
    assert MembershipApplicationFile.objects.get(pk=payload["asset_id"]).object_key == key
    assert store.objects == {key: data}

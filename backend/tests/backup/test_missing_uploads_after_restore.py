"""After a restore the staging file is not there: the check ends as failed instead of retrying for ever."""
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from apps.accounts.saved_details import storage as resume
from apps.accounts.saved_details.errors import SavedDetailsError
from apps.events.staged_forms.storage import StageStorage
from apps.payments.event_payouts.attachment_storage import FinanceStorage
from apps.makerspaces.private_upload_transport import PrivateTransportError


def _answering(code, *, bucket_there=True):
    def head_object(**_kwargs):
        raise ClientError({"Error": {"Code": code}}, "HeadObject")

    def list_objects_v2(**_kwargs):
        if not bucket_there:
            raise ClientError({"Error": {"Code": "NoSuchBucket"}}, "ListObjectsV2")
        return {}
    return SimpleNamespace(head_object=head_object, list_objects_v2=list_objects_v2)


def test_a_wrong_bucket_name_never_ends_a_check_as_failed(monkeypatch):
    with pytest.raises(PrivateTransportError) as refused:
        FinanceStorage(sdk=_answering("404", bucket_there=False), bucket_name="wrong").head("staging/x")
    assert refused.value.status == 503
    monkeypatch.setattr(resume, "client", lambda public=False, timeout_seconds=2: _answering("404", bucket_there=False))
    with pytest.raises(SavedDetailsError) as kept:
        resume.verify_resume(SimpleNamespace(staging_key="x", size_bytes=1))
    assert kept.value.detail["code"] == "storage_unavailable"
    stage = StageStorage(_answering("404", bucket_there=False), None, "wrong")
    with pytest.raises(PrivateTransportError) as waiting:
        stage.read_uploaded(SimpleNamespace(staging_key="x", expected_bytes=1))
    assert waiting.value.status == 503


def test_a_stage_form_file_that_is_definitely_gone_ends_as_failed():
    with pytest.raises(PrivateTransportError) as refused:
        StageStorage(_answering("404"), None, "b").read_uploaded(
            SimpleNamespace(staging_key="x", expected_bytes=1))
    assert refused.value.code == "stage_file_invalid"


@pytest.mark.parametrize("code,status", [("404", 410), ("InternalError", 503)])
def test_a_receipt_check_ends_only_on_a_definite_absence(code, status):
    with pytest.raises(PrivateTransportError) as refused:
        FinanceStorage(sdk=_answering(code), bucket_name="b").head("staging/x")
    assert refused.value.status == status


@pytest.mark.parametrize("code,answer", [("404", "upload_missing"), ("InternalError", "storage_unavailable")])
def test_a_resume_check_ends_only_on_a_definite_absence(monkeypatch, code, answer):
    monkeypatch.setattr(resume, "client", lambda public=False, timeout_seconds=2: _answering(code))
    with pytest.raises(SavedDetailsError) as refused:
        resume.verify_resume(SimpleNamespace(staging_key="x", size_bytes=1))
    assert refused.value.detail["code"] == answer

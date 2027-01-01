"""After a restore the staging file is not there: the check ends as failed instead of retrying for ever."""
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from apps.accounts.saved_details import storage as resume
from apps.accounts.saved_details.errors import SavedDetailsError
from apps.payments.event_payouts.attachment_storage import FinanceStorage
from apps.makerspaces.private_upload_transport import PrivateTransportError


def _answering(code):
    def head_object(**_kwargs):
        raise ClientError({"Error": {"Code": code}}, "HeadObject")
    return SimpleNamespace(head_object=head_object)


@pytest.mark.parametrize("code,status", [("404", 410), ("InternalError", 503)])
def test_a_receipt_check_ends_only_on_a_definite_absence(code, status):
    with pytest.raises(PrivateTransportError) as refused:
        FinanceStorage(sdk=_answering(code), bucket_name="b").head("staging/x")
    assert refused.value.status == status


@pytest.mark.parametrize("code,answer", [("404", "upload_missing"), ("InternalError", "storage_unavailable")])
def test_a_resume_check_ends_only_on_a_definite_absence(monkeypatch, code, answer):
    monkeypatch.setattr(resume, "client", lambda: _answering(code))
    with pytest.raises(SavedDetailsError) as refused:
        resume.verify_resume(SimpleNamespace(staging_key="x", size_bytes=1))
    assert refused.value.detail["code"] == answer

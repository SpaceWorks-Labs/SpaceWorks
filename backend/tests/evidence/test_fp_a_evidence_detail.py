from unittest.mock import Mock, call

import pytest

from apps.audit.models import AuditLog
from apps.evidence.storage import staging_key
from tests.test_evidence import authenticated_client, detail_url, make_member, make_photo, make_space


@pytest.mark.django_db
def test_missing_evidence_object_returns_a_typed_conflict(monkeypatch):
    space = make_space("fp-a-missing-photo")
    user = make_member("fp-a-evidence-viewer", space)
    photo = make_photo(space, user)
    object_exists = Mock(return_value=False)
    presign = Mock()
    monkeypatch.setattr("apps.evidence.views.object_exists", object_exists)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", presign)

    response = authenticated_client(user).get(detail_url(photo))

    assert response.status_code == 409
    assert response.json() == {
        "code": "evidence_not_uploaded",
        "detail": "Evidence has not been uploaded.",
    }
    assert object_exists.call_args_list == [call(photo.object_key), call(staging_key(photo.object_key))]
    presign.assert_not_called()
    assert not AuditLog.objects.filter(action="evidence.viewed", makerspace=space).exists()

"""Decision 1129(b): deciding a restore that does not exist is a typed 404, never a DoesNotExist 500."""
import uuid

import pytest

from tests.r2_superadmin_local.helpers import api, superadmin

pytestmark = pytest.mark.django_db


def test_an_unknown_restore_id_is_a_typed_404():
    root = api(superadmin())
    response = root.post(f"/api/v1/admin/platform/restores/{uuid.uuid4()}/decision", {"decision": "abort"}, format="json")
    assert response.status_code == 404
    assert response.json().get("detail")

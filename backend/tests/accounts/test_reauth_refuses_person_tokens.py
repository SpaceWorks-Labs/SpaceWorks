"""Re-authentication routes refuse a personal or OAuth token with a typed 403 (backend-B23 F3)."""
from types import SimpleNamespace
from unittest import mock

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts import reauthentication


def test_a_person_token_is_refused_not_a_server_error():
    token_row = object()  # a PersonalAccessToken / OAuth AccessToken model has no `.get`
    request = SimpleNamespace(user=SimpleNamespace(deletion_requested_at=None), auth=token_row,
                              person_credential=token_row)
    with mock.patch.object(reauthentication, "active"), pytest.raises(PermissionDenied):
        reauthentication.require_recent_reauth(request)

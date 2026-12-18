"""Invalid refresh and logout origins receive the ordinary CSRF refusal."""

from types import SimpleNamespace

import pytest
from django.conf import settings
from rest_framework.exceptions import PermissionDenied

from apps.accounts.auth_cookies import assert_csrf


@pytest.mark.parametrize("header", ["Origin", "Referer"])
def test_malformed_csrf_origin_is_refused(header):
    request = SimpleNamespace(headers={settings.AUTH_REFRESH_CSRF_HEADER: "1", header: "https://["})

    with pytest.raises(PermissionDenied) as caught:
        assert_csrf(request, surface="member")

    assert (caught.value.status_code, caught.value.get_codes()) == (403, "permission_denied")
    assert str(caught.value.detail) == "Origin not allowed."

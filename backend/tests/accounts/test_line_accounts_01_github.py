"""GitHub device callbacks require a configured public application origin."""

import pytest

from apps.accounts.github_browser import GithubUnavailable
from apps.accounts.github_native import native_redirect_uri


@pytest.mark.parametrize("base", ["https://[", "https://app.example.test?mode=test", "https://app.example.test#section"])
def test_malformed_native_callback_base_is_typed_provider_unavailability(settings, base):
    settings.PUBLIC_APP_BASE_URL = base
    with pytest.raises(GithubUnavailable):
        native_redirect_uri()

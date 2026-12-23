"""line-web-01-r2 F8: a social restore only hands out an address on the configured provider's own https origin.

The browser follows `authorization_url` blindly, so the server refuses (typed 503 `reauth_unavailable`) any address
whose origin is not the provider's authorization endpoint origin, before an intent is stored.
"""

import pytest

from apps.accounts import account_restore_social as service
from apps.accounts.reauthentication_intents import ProviderUnavailable

ENDPOINT = "https://provider.example/authorize"


def test_an_address_on_the_endpoint_origin_is_returned_unchanged():
    url = ENDPOINT + "?client_id=a&state=b"
    assert service.checked_authorization_url(url, ENDPOINT) == url
    assert service.checked_authorization_url("https://PROVIDER.example:443/other?x=1", ENDPOINT)


@pytest.mark.parametrize("url", [
    "https://evil.example/authorize?client_id=a",  # another host than the configured endpoint
    "https://provider.example:8443/authorize?x=1",  # another port of the same host is another origin
    "http://provider.example/authorize?x=1",  # downgraded scheme
    "javascript:alert(1)",
    "https://user@provider.example/authorize?x=1",  # credentials in the authority
    "https://provider.example\\@evil.example/authorize?x=1",  # browsers and Python disagree on this host
])
def test_an_address_off_the_endpoint_origin_is_refused(url):
    with pytest.raises(ProviderUnavailable) as caught:
        service.checked_authorization_url(url, ENDPOINT)
    assert caught.value.status_code == 503 and caught.value.default_code == "reauth_unavailable"


@pytest.mark.parametrize("endpoint", [
    "http://provider.example/authorize",
    "https://provider.example\\@evil.example/authorize",
    "https://user:pw@provider.example/authorize",
])
@pytest.mark.django_db
def test_a_provider_with_an_unsafe_authorization_endpoint_is_refused_and_stores_nothing(endpoint, monkeypatch, settings):
    from rest_framework.test import APIRequestFactory

    from apps.accounts.models_account_restore import AccountRestoreIntent
    from apps.audit.models import AuditLog
    from tests.accounts.test_reauthentication import ORIGIN

    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    monkeypatch.setattr(service, "_provider", lambda key: (None, endpoint, "audience"))
    request = APIRequestFactory().post("/", {}, HTTP_ORIGIN=ORIGIN)
    request.auth = None
    with pytest.raises(ProviderUnavailable):
        service.start_social(request, username="nobody-f8", provider="oidc:test", redirect_uri=ORIGIN + "/restore-callback")
    assert not AccountRestoreIntent.objects.exists()
    assert not AuditLog.objects.filter(action="auth.account_restore_social_started").exists()

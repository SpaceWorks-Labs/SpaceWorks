"""OIDC refuses invalid discovery data and expired attempts at the lock boundary."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts import oidc_browser_attempts as attempts, oidc_browser_http as oidc
from apps.accounts.models_oidc_browser import OidcBrowserAttempt


@pytest.mark.parametrize("endpoint", ["https://[", "https://id.example.test:invalid"])
def test_invalid_discovery_endpoint_is_refused(endpoint):
    assert oidc._is_https_endpoint(endpoint) is False


@pytest.mark.parametrize("methods", [[{}], "client_secret_basic", None])
def test_invalid_clerk_auth_methods_return_provider_unavailability(methods):
    with pytest.raises(oidc.OidcProviderUnavailable):
        oidc._clerk_auth_method({"token_endpoint_auth_methods_supported": methods}, has_secret=False)


@pytest.mark.django_db
def test_browser_attempt_uses_the_expiry_clock_after_the_row_lock(monkeypatch):
    now = timezone.now()
    deadline = now + timedelta(seconds=1)
    origin = "https://app.example.test"
    attempt = OidcBrowserAttempt.objects.create(
        provider="oidc:test", state_digest=attempts._digest("state", "test-state"),
        nonce_digest=attempts.nonce_digest("test-nonce"), code_verifier="test-verifier",
        redirect_uri=f"{origin}/callback", origin=origin, expires_at=deadline,
    )
    lock_started = False
    lock = OidcBrowserAttempt.objects.select_for_update

    def select_for_update(*args, **kwargs):
        nonlocal lock_started
        lock_started = True
        return lock(*args, **kwargs)

    monkeypatch.setattr(OidcBrowserAttempt.objects, "select_for_update", select_for_update)
    monkeypatch.setattr(attempts.timezone, "now", lambda: deadline if lock_started else now)

    with pytest.raises(attempts.OidcAttemptRejected):
        attempts.consume_attempt(SimpleNamespace(headers={"Origin": origin}), state="test-state", nonce="test-nonce")

    attempt.refresh_from_db()
    assert attempt.consumed_at == deadline

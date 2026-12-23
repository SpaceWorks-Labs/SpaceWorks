"""aud-security P2-F26, P2-F27: strict by default; inline scripts and the docs CDN only where they are needed."""

from unittest import mock

import pytest
from django.http import HttpResponse
from django.test import RequestFactory

from apps.accounts.social_csp import SocialCspMiddleware
from config.admin_access_csp import AdminCspEvalMiddleware
from csp.middleware import CSPMiddleware

GOOGLE = {"google": ("https://accounts.google.com", "https://oauth2.googleapis.com")}


def _policy(path, own=None):
    def view(_request):
        response = HttpResponse("<p>page</p>")
        if own:
            response["Content-Security-Policy"] = own
        return response
    chain = SocialCspMiddleware(CSPMiddleware(AdminCspEvalMiddleware(view)))
    header = chain(RequestFactory().get(path))["Content-Security-Policy"]
    return {part.split()[0]: part.split()[1:] for part in header.split(";") if part.split()}


@pytest.mark.parametrize("path", ["/share/e/abc/", "/share/profiles/ada/", "/mfa/control/", "/docs/other"])
def test_a_public_page_allows_no_inline_script_and_no_cdn(path):
    with mock.patch("apps.accounts.social_csp.social_csp_origins", return_value={}):
        policy = _policy(path)
    assert policy["script-src"] == ["'self'", "'wasm-unsafe-eval'"]
    assert not any("jsdelivr" in value for values in policy.values() for value in values)


@pytest.mark.parametrize("path,inline,cdn", [
    ("/control/", True, False), ("/docs/", True, True), ("/redoc/", True, True), ("/api/docs/", True, True), ("/", True, True)])
def test_the_console_and_the_api_docs_keep_what_they_need(path, inline, cdn):
    with mock.patch("apps.accounts.social_csp.social_csp_origins", return_value={}):
        script = _policy(path)["script-src"]
    assert ("'unsafe-inline'" in script, "https://cdn.jsdelivr.net" in script) == (inline, cdn)


def test_sign_in_origins_never_widen_a_locked_down_page():
    with mock.patch("apps.accounts.social_csp.social_csp_origins", return_value=GOOGLE):
        assert "https://accounts.google.com" in _policy("/control/")["script-src"]
        for own in ("default-src 'none'; style-src 'unsafe-inline'", "sandbox; default-src 'none'"):
            assert "script-src" not in _policy("/embed/hub/x/", own)

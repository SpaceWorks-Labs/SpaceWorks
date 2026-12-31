"""JSON exchanges exercise real callers, typed refusals and provider redaction."""
import json
from importlib import import_module
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import assert_no_secret, exact_error, invoke_failure
from tests.census.completion_http_faults_D06 import HttpFault
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.area_auth, pytest.mark.area_notifications, pytest.mark.area_mobile]

OWNERS = {
    "apps/accounts/apple_credentials.py": ("apple_post",),
    "apps/accounts/attestation_apple.py": ("verify_with_provider",),
    "apps/accounts/attestation_google.py": ("service_account_access_token",),
    "apps/accounts/attestation_play_integrity.py": ("_decode",),
    "apps/integrations/platform_credential_checks.py": ("check_whatsapp",),
    "apps/integrations/push_fcm.py": ("fcm_access_token", "send_fcm"),
    "apps/integrations/push_firebase_browser.py": ("send_challenge", "send_inbox_hint"),
    "apps/audit/anchors_http.py": ("HttpCollectorAnchorSink._get", "HttpCollectorAnchorSink._post"),
    "apps/managed_hosting/online.py": ("_razorpay_link", "_razorpay_close"),
    "apps/managed_hosting/online_lookup.py": ("_razorpay_page",),
}


def _service_account(module, monkeypatch):
    account = {"type": "service_account", "client_email": "census@example.test", "private_key": "local-key",
               "project_id": "census-project", "token_uri": "https://oauth2.googleapis.com/token"}
    monkeypatch.setattr(module.jwt, "encode", Mock(return_value="local-assertion"))
    return NS(get_fcm_service_account=lambda: json.dumps(account),
              get_play_integrity_service_account=lambda: json.dumps(account))


def _prepare(site, fault, monkeypatch, settings):
    module = import_module(site.module)
    method = site.callee.rsplit(".", 1)[-1]
    fault.requests(module, method)
    expected, message = None, None
    if site.owner == "apple_post":
        monkeypatch.setattr(module, "client_secret", lambda _: "local-assertion")
        user = NS(pk=11, account_kind="member", retired_at=None, merged_into_id=None)
        call = lambda: module.store_refresh_credential(user, {"aud": "census", "sub": "subject"}, "code")
    elif site.owner == "verify_with_provider":
        from apps.accounts.attestation import AttestationRejected, AttestationUnavailable
        expected = AttestationRejected if fault.fault == "http_503" else AttestationUnavailable
        message = "Attestation was rejected." if fault.fault == "http_503" else "Device attestation is unavailable."
        challenge = NS(platform="apple", app_id="app", signing_identity="signature", environment="production")
        call = lambda: module.verify_with_provider("https://provider.invalid/verify", "token", challenge, "nonce", {})
    elif site.owner == "service_account_access_token":
        from apps.accounts.attestation import AttestationUnavailable
        row = _service_account(module, monkeypatch)
        monkeypatch.setattr(module.PlatformAttestationSettings.objects, "filter", Mock(return_value=Mock(first=lambda: row)))
        expected, message = AttestationUnavailable, "Device attestation is unavailable."
        call = module.service_account_access_token
    elif site.owner == "_decode":
        from apps.accounts.attestation import AttestationUnavailable
        monkeypatch.setattr(module, "service_account_access_token", lambda: "access-token")
        expected, message = AttestationUnavailable, "Device attestation is unavailable."
        call = lambda: module._decode("org.example.app", "integrity-token")
    elif site.owner == "check_whatsapp":
        fault.wire = True
        settings.WHATSAPP_META_GRAPH_VERSION = "v23.0"
        expected = module.ProviderTestFailed
        call = lambda: module.check_whatsapp(NS(pk=1, get_secret=lambda _: "secret", phone_number_id="123"))
    elif site.path.endswith("push_fcm.py") or site.path.endswith("push_firebase_browser.py"):
        from apps.integrations.push_fcm import PushProviderError
        expected = PushProviderError
        fault.wire = site.owner != "fcm_access_token"
        if site.owner == "fcm_access_token":
            row = _service_account(module, monkeypatch)
            call = lambda: module.fcm_access_token(row)
        else:
            monkeypatch.setattr(module, "fcm_access_token", lambda *a, **kw: ("access-token", "census-project"))
            call = {
                "send_fcm": lambda: module.send_fcm(NS(), "token", "Title", "Body", {}),
                "send_challenge": lambda: module.send_challenge(NS(), "census-project", "fid", "challenge", "nonce"),
                "send_inbox_hint": lambda: module.send_inbox_hint(NS(), "census-project", "fid", "epoch"),
            }[site.owner]
    elif site.path.endswith("anchors_http.py"):
        from apps.audit.anchors_base import AnchorInvalidEvidence, AnchorTransportError
        settings.AUDIT_ATTESTATION_HTTP_URL = "https://provider.invalid/anchors"
        settings.AUDIT_ATTESTATION_HTTP_BEARER_TOKEN = "secret"
        sink = module.HttpCollectorAnchorSink()
        expected = AnchorInvalidEvidence if fault.fault == "malformed" else AnchorTransportError
        identity = ("deployment", "scope", "signer", 1)
        envelope = {"payload": {"deployment_id": "deployment", "scope": "scope",
                               "signer_fingerprint": "signer", "batch_seq": 1}}
        call = (lambda: sink.fetch(identity)) if site.owner.endswith("_get") else (lambda: sink.publish(envelope))
    else:
        from apps.managed_hosting import online
        expected = online.ProviderUnavailable
        invoice = NS(pk=1, currency="INR", amount_minor=100, number="INV-1", checkout_marker="census")
        row = NS(razorpay_key_id="public", secret=lambda _: "secret")
        if site.owner == "_razorpay_page":  # decision 1119: reads the open link; an unreachable provider refuses, never reuses
            call = lambda: online._live(row, "razorpay", "plink_census", invoice)
        elif site.owner == "_razorpay_close":  # best-effort cancel of a superseded link: logged, never raised
            expected = None
            call = lambda: module._razorpay_close(row, "plink_census")
        else:
            call = lambda: module._razorpay_link(row, invoice, "https://space.invalid/back")
    return call, expected, message


@pytest.mark.parametrize("site", sites_for("requests_completion"), ids=lambda site: site.key)
@pytest.mark.parametrize("fault", FAULTS)
def test_requests_completion_refuses_selected_call(site, fault, monkeypatch, settings, caplog):
    injected = HttpFault(site, fault, monkeypatch)
    call, expected, message = _prepare(site, injected, monkeypatch, settings)
    result, error = invoke_failure(call, injected)
    if site.owner == "_razorpay_close":
        # Closure confirmation follows the HTTP status. A 200 with a bad body succeeds.
        assert result is (fault == "malformed") and error is None
        assert [(r.getMessage(), r.__dict__.get("provider")) for r in caplog.records if r.name == "apps.managed_hosting.online"] == (
            [] if fault == "malformed" else [("hosting_checkout_close_failed", "razorpay")])
    elif expected is None:
        assert (result, error) == (None, None)
        assert [(r.getMessage(), r.__dict__.get("user_id")) for r in caplog.records] == [
            ("apple_credential_exchange_failed", 11)]
    else:
        exact_error(error, expected)
        if message is not None:
            assert str(error) == message
        assert result is None
        if hasattr(error, "invalid_token"):
            assert error.invalid_token is False
        if site.owner == "check_whatsapp":
            assert (error.status_code, str(error.detail["code"])) == (503, "provider_test_failed")
        if site.path.endswith(("online.py", "online_lookup.py")):
            assert (error.status_code, str(error.detail["code"])) == (409, "online_billing_unavailable")
    assert_no_secret(caplog.records)

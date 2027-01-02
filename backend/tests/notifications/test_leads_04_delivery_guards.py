from unittest.mock import create_autospec
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from django.core.cache.backends.locmem import LocMemCache
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.integrations import delivery_lease
from apps.integrations.mail_providers import outbox
from apps.integrations.mail_providers.budget import BudgetDeferred
from apps.integrations.models import EmailLog
from apps.notifications import views_browser_alerts as alerts
from apps.notifications import views_browser_firebase as firebase


@pytest.mark.parametrize(("code", "expected_status"), [
    ("email_budget_account_policy_changed", EmailLog.Status.FAILED),
    ("email_budget_identity_mismatch", EmailLog.Status.FAILED),
    ("email_acceptance_uncertain", EmailLog.Status.PENDING),
])
def test_email_budget_refusal_distinguishes_failure_from_uncertain_acceptance(monkeypatch, code, expected_status):
    log = SimpleNamespace(source_kind="events.ticket_claim", makerspace=None, status=EmailLog.Status.SENDING)
    save = Mock()
    record = Mock()
    monkeypatch.setattr(delivery_lease, "lease_save", save)
    monkeypatch.setattr(outbox.audit, "record", record)

    assert outbox.defer_delivery(log, BudgetDeferred(code)) is log

    assert (log.status, log.error, log.email_retryable) == (expected_status, code, False)
    save.assert_called_once_with(log, ["status", "error", "email_retry_at", "email_retryable", "updated_at"])
    record.assert_called_once_with(None, "email.budget_deferred", makerspace=None, target=log,
                                   meta={"reason": code, "retryable": False})


@pytest.mark.parametrize(("view", "proof_method", "extra"), [
    (firebase.BrowserFirebaseBeginView, "begin", {"challenge_id": str(UUID(int=1))}),
    (firebase.BrowserFirebaseConfirmView, "confirm", {"challenge": str(UUID(int=1)), "nonce": "a" * 43}),
])
def test_browser_firebase_ignores_configuration_outside_platform_singleton(monkeypatch, view, proof_method, extra):
    stray = SimpleNamespace(pk=2, fcm_configured=True)
    manager = Mock()
    manager.first.return_value = stray
    manager.filter.return_value.first.return_value = None
    monkeypatch.setattr(firebase, "PlatformPushSettings", SimpleNamespace(objects=manager))
    monkeypatch.setattr(firebase, "effective", lambda row: {
        "configured": row is stray, "config": {"project_id": "push-project"},
    })
    monkeypatch.setattr(firebase.Base, "space", lambda self, request, pk: SimpleNamespace(pk=pk))
    monkeypatch.setattr(firebase.Base, "throttle_classes", [])
    monkeypatch.setattr(firebase, "tenant_write", lambda _pk: nullcontext())
    monkeypatch.setattr(firebase, "lock_makerspace", create_autospec(firebase.lock_makerspace))
    monkeypatch.setattr(firebase, "record", Mock())
    send = Mock(return_value={})
    monkeypatch.setattr(firebase.proof, proof_method, send)
    request = APIRequestFactory().post("/", {"project_id": "push-project", "fid": "a" * 12, **extra}, format="json")
    force_authenticate(request, user=SimpleNamespace(pk=42, is_authenticated=True))

    response = view.as_view()(request, makerspace_id=10)

    assert (response.status_code, response.data["code"]) == (404, "not_found")
    send.assert_not_called()


def test_browser_subscription_throttle_limits_only_opted_in_writes(settings, monkeypatch):
    factory = APIRequestFactory()
    person = SimpleNamespace(pk=43, is_authenticated=True)
    view = alerts.BrowserAlertSubscriptionView
    monkeypatch.setattr(view, "throttle_classes", [])
    monkeypatch.setattr(alerts.BrowserAlertSubscribeThrottle, "cache", LocMemCache("browser-subscribe", {}))
    monkeypatch.setattr(view, "post", lambda self, request, makerspace_id: Response(status=200))
    monkeypatch.setattr(view, "delete", lambda self, request, makerspace_id: Response(status=200))

    def request(method):
        req = method("/")
        force_authenticate(req, user=person)
        return view.as_view()(req, makerspace_id=10)

    settings.WEB_PUSH_BROWSER_SUBSCRIPTION_LIMITS_ENABLED = True
    for _ in range(30):
        assert request(factory.post).status_code == 200
    denied = request(factory.post)
    assert (denied.status_code, denied.data["code"]) == (429, "throttled")
    assert request(factory.delete).status_code == 200

    settings.WEB_PUSH_BROWSER_SUBSCRIPTION_LIMITS_ENABLED = False
    assert request(factory.post).status_code == 200

"""OIDC discovery fails through the real API before creating a login attempt."""
import logging

import pytest
from django.core.cache import cache
from django.db import transaction
from rest_framework.test import APIClient

from apps.accounts import oidc_browser_http
from apps.accounts.models import User
from apps.accounts.models_oidc_browser import OidcBrowserAttempt
from apps.accounts.models_social import SocialIdentity
from apps.audit.models import AuditLog
from tests.accounts.oidc_browser_helpers import make_provider
from tests.census.faults_census_D06 import FAULTS, requests_fault
from tests.census.adapters.serializer_factory_D06 import World, prepare

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_member_accounts]


@pytest.fixture(scope="module")
def oidc_provider(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), transaction.atomic():
        yield make_provider()
        transaction.set_rollback(True)


def _start():
    world = World(clients={"browser": APIClient()})
    return prepare("/api/v1/auth/social/oidc/campus/authorize", "POST", world,
                   headers={"HTTP_ORIGIN": "http://localhost:5000"}).send()


@pytest.mark.parametrize("fault", FAULTS)
def test_oidc_discovery_api_is_exact_503_without_partial_identity(fault, oidc_provider, monkeypatch):
    cache.clear()
    models = (User, SocialIdentity, OidcBrowserAttempt, AuditLog)
    before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
    send, _reply = requests_fault(monkeypatch, oidc_browser_http.requests, "get", fault)
    response = _start()
    assert (response.status_code, response.json()) == (503, {
        "code": "social_unavailable", "detail": "Social sign-in is unavailable."})
    send.assert_called_once()
    assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before


class IdentityDiagnosticFailure(AssertionError):
    pass


@pytest.mark.parametrize("fault", FAULTS)
def test_oidc_discovery_failure_has_structured_diagnostic(fault, oidc_provider, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    cache.clear()
    send, _reply = requests_fault(monkeypatch, oidc_browser_http.requests, "get", fault)
    response = _start()
    send.assert_called_once()
    assert (response.status_code, response.json()) == (503, {
        "code": "social_unavailable", "detail": "Social sign-in is unavailable."})
    logs = [(r.__dict__.get("provider_id"), r.__dict__.get("error_code"))
            for r in caplog.records if r.name == "apps.accounts.views_oidc_browser"]
    if logs != [(oidc_provider.pk, "social_unavailable")]:
        raise IdentityDiagnosticFailure(f"Expected provider availability log, got {logs!r}")


@pytest.mark.parametrize("fault", FAULTS)
def test_oidc_discovery_preserves_identity_and_logs_failure(fault, oidc_provider, monkeypatch, caplog):
    cache.clear()
    caplog.set_level(logging.WARNING)
    models = (User, SocialIdentity, OidcBrowserAttempt, AuditLog)
    before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
    send, _reply = requests_fault(monkeypatch, oidc_browser_http.requests, "get", fault)
    response = _start()
    send.assert_called_once()
    assert (response.status_code, response.json()) == (503, {
        "code": "social_unavailable", "detail": "Social sign-in is unavailable."})
    assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before
    assert [(r.__dict__.get("provider_id"), r.__dict__.get("error_code")) for r in caplog.records
            if r.name == "apps.accounts.views_oidc_browser"] == [(oidc_provider.pk, "social_unavailable")]

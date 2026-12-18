"""Optional Apple credential storage and font preparation preserve their callers."""
import logging
from unittest.mock import Mock

import pytest

from apps.audit.models import AuditLog
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import assert_no_secret, invoke_failure
from tests.census.completion_http_faults_D06 import HttpFault
from tests.census.faults_census_D06 import FAULTS
from tests.census.test_completion_account_flow_D06 import account_world  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_membership]


class FontAvailabilityDiagnosticFailure(AssertionError):
    pass


@pytest.mark.parametrize("fault", FAULTS)
def test_apple_credential_exchange_preserves_existing_identity(fault, account_world, monkeypatch, caplog):
    from apps.accounts import apple_credentials as apple
    from apps.accounts.models import User
    from apps.accounts.models_account_purge import AppleRefreshCredential
    from apps.accounts.models_social import SocialIdentity
    models = (User, SocialIdentity, AppleRefreshCredential, AuditLog)
    before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
    site = next(site for site in sites_for("requests_completion") if site.owner == "apple_post")
    injected = HttpFault(site, fault, monkeypatch)
    injected.requests(apple, "post")
    monkeypatch.setattr(apple, "client_secret", lambda _: "local-assertion")
    caplog.set_level(logging.WARNING)
    result, error = invoke_failure(lambda: apple.store_refresh_credential(account_world.actor,
        {"aud": "census", "sub": "subject"}, "authorization-code"), injected)
    assert (result, error) == (None, None)
    assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before
    assert [(r.getMessage(), r.__dict__.get("user_id")) for r in caplog.records
            if r.name == apple.__name__] == [("apple_credential_exchange_failed", account_world.actor.pk)]
    assert_no_secret(caplog.records)


@pytest.mark.parametrize("fault", FAULTS)
def test_font_worker_retains_unavailable_state_without_artifact_or_audit(fault, monkeypatch, caplog):
    from apps.card_designs import font_fetch
    from apps.card_designs.models import CardFont
    row = CardFont.objects.create(family="Census Flow D06", weight=400)
    before = list(AuditLog.objects.order_by("pk").values())
    site = next(site for site in sites_for("httpx_completion") if site.owner == "_css")
    injected = HttpFault(site, fault, monkeypatch, wire=True)
    injected.httpx("get")
    # Fail below the genuine CSS fetch, before any private object can be written.
    caplog.set_level(logging.WARNING)
    assert font_fetch.fetch_family(row.family) == 0
    injected.reached()
    row.refresh_from_db()
    assert (row.state, row.error, row.font_key, row.sha256, row.fetched_at) == (
        "failed", "catalogue_unreachable", "", "", None)
    assert list(AuditLog.objects.order_by("pk").values()) == before
    logs = [r for r in caplog.records if r.name == font_fetch.__name__
            and r.__dict__.get("error_code") == "catalogue_unreachable"]
    if len(logs) != 1:
        raise FontAvailabilityDiagnosticFailure("Expected one sanitized font-worker diagnostic")
    assert_no_secret(caplog.records)

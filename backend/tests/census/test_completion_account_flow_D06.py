"""KMS-backed owner HTTP reads, OTP workers and cached profile refresh failures."""
import logging
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from tests.census.adapters.d06_runtime import module_seed
from tests.census.adapters.serializer_factory_D06 import World
from tests.census.faults_census_D06 import FAULTS, assert_sanitized, sdk_fault, urllib_fault

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_sms,
              pytest.mark.area_member_accounts, pytest.mark.area_membership]


class AccountAvailabilityDiagnosticFailure(AssertionError):
    """The actual HTTP refusal lacks its structured availability diagnostic."""


@pytest.fixture(scope="module")
def account_world(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), module_seed():
        yield World.seed()


def _rows(*models):
    return {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}


@pytest.mark.parametrize("fault", FAULTS)
def test_kms_owner_read_is_503_without_key_or_vault_writes(
        fault, account_world, settings, monkeypatch, caplog):
    from apps.accounts.saved_details.models import MemberSavedDetail, SavedDetailCommandReceipt
    from apps.encryption.account_models import AccountPiiKey, PiiAccountWriteFence
    from apps.encryption.account_readiness import AccountKmsBroker
    settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
    settings.ACCOUNT_PII_KEY_BROKER = "aws_kms"
    settings.ACCOUNT_PII_AWS_KMS_KEY_ID = "census-account-key"
    sdk = Mock()
    selected = sdk_fault(sdk, "encrypt", fault)
    monkeypatch.setattr(AccountKmsBroker, "_client", lambda _: sdk)
    before = _rows(AccountPiiKey, PiiAccountWriteFence, MemberSavedDetail, SavedDetailCommandReceipt, AuditLog)
    caplog.set_level(logging.WARNING)
    response = account_world.clients["browser"].get("/api/v1/member/saved-details/")
    selected.assert_called_once()
    assert (response.status_code, response.json()) == (503, {
        "code": "saved_details_unavailable", "detail": "Protected details are unavailable. Try again.", "fields": {}})
    assert _rows(AccountPiiKey, PiiAccountWriteFence, MemberSavedDetail, SavedDetailCommandReceipt, AuditLog) == before
    logs = [(r.__dict__.get("user_id"), r.__dict__.get("error_code")) for r in caplog.records
            if r.name.startswith("apps.") and r.__dict__.get("error_code") == "saved_details_unavailable"]
    if logs != [(account_world.actor.pk, "saved_details_unavailable")]:
        raise AccountAvailabilityDiagnosticFailure(f"Expected one owner availability diagnostic, got {logs!r}")
    assert_sanitized(caplog.records)


@pytest.mark.parametrize("fault", FAULTS)
def test_otp_worker_records_failed_send_without_person_or_audit_change(fault, settings, monkeypatch, caplog):
    from apps.integrations import sms
    from apps.integrations.models_sms import PlatformSmsSettings
    from apps.integrations.models_tracking import SmsSendLog
    from apps.integrations.sms import twilio
    row = PlatformSmsSettings.load()
    row.is_enabled, row.provider = True, "twilio"
    row.account_sid, row.from_number = "AC" + "1" * 32, "+15550001111"
    row.set_auth_token("2" * 32)
    row.save()
    before = _rows(User, AuditLog)
    log_ids = set(SmsSendLog.objects.values_list("pk", flat=True))
    selected, _reply = urllib_fault(monkeypatch, twilio.urllib_request, fault)
    caplog.set_level(logging.WARNING)
    assert sms.send_sms_now(to="+15550002222", body="Verification code: 123456") == "failed"
    selected.assert_called_once()
    assert _rows(User, AuditLog) == before
    assert list(SmsSendLog.objects.exclude(pk__in=log_ids).values_list(
        "purpose", "provider_source", "status")) == [("authentication", "platform", "failed")]
    assert [(r.getMessage(), r.__dict__.get("provider")) for r in caplog.records
            if r.name == twilio.__name__] == [
        ("sms_send_rejected" if fault == "http_503" else "sms_send_failed", "twilio")]
    assert_sanitized(caplog.records)


@pytest.mark.parametrize("fault", FAULTS)
def test_github_profile_refresh_keeps_last_known_count(fault, account_world, settings, monkeypatch, caplog):
    from apps.makerspaces import github_contributions as github
    from apps.makerspaces.models import AccountProfile
    settings.GITHUB_API_TOKEN = "private"
    profile, _ = AccountProfile.objects.get_or_create(user=account_world.actor)
    AccountProfile.objects.filter(pk=profile.pk).update(github_username="Example", github_contributions=17,
                                                       github_synced_at=None)
    profile.refresh_from_db()
    before = AccountProfile.objects.filter(pk=profile.pk).values().get()
    audits = _rows(AuditLog)
    selected, _reply = urllib_fault(monkeypatch, github.urllib.request, fault)
    caplog.set_level(logging.WARNING)
    assert github.refresh(profile) is False
    selected.assert_called_once()
    after = AccountProfile.objects.filter(pk=profile.pk).values().get()
    assert after["github_synced_at"] is not None
    assert {k: v for k, v in after.items() if k != "github_synced_at"} == {
        k: v for k, v in before.items() if k != "github_synced_at"}
    assert _rows(AuditLog) == audits
    assert [(r.getMessage(), r.__dict__.get("error_code")) for r in caplog.records
            if r.name == github.__name__] == [("github_contributions_failed", "github_contributions_failed")]
    assert_sanitized(caplog.records)

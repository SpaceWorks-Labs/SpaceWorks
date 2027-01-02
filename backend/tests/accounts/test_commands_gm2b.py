"""GAP-MEMBER2B (decisions 1169, 1172): the accounts, apiclients and mail host commands, run once and run again.

Each command is a host-side operator tool (the server shell is its gate), so the two cells that matter are `run`
(the exact effect and the exact output) and `rerun_idempotent` (a second run changes nothing, or reports exactly that).
"""
from io import StringIO

import pytest
from cryptography.fernet import Fernet
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import IPAccessRule, IPAutoBlock, User
from apps.accounts.models_devices import NativeAppRegistration
from apps.accounts.models_mfa import UserMFA
from apps.accounts.models_social import PlatformSocialAuthSettings
from apps.accounts.models_webauthn import WebAuthnCredential
from apps.apiclients.models import ApiClient
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from django.utils import timezone
from tests.accounts.account_factories import make_staff
from tests.accounts.mfa_helpers import enrolled

pytestmark = pytest.mark.django_db
PASSWORD = "Gm2b command password 19!"


@pytest.fixture(autouse=True)
def keys(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()


def out(name, *args, **options):
    buffer = StringIO()
    call_command(name, *args, stdout=buffer, stderr=StringIO(), **options)
    return buffer.getvalue()


def test_provision_native_app_registrations_dry_run_then_create_writes_one_approved_global_row(settings):
    settings.DEVICE_ATTESTATION_APPS = {"android": {"org.spaceworks.app": {"environments": ["production"]}}}
    assert out("provision_native_app_registrations", dry_run=True).splitlines() == [
        "would create android/org.spaceworks.app/production", "created=1 already_present=0"]
    assert NativeAppRegistration.objects.count() == 0
    assert out("provision_native_app_registrations").splitlines() == [
        "created android/org.spaceworks.app/production", "created=1 already_present=0"]
    row = NativeAppRegistration.objects.get()
    assert (row.makerspace_id, row.app_id, row.platform, row.environment, row.status) == (
        None, "org.spaceworks.app", "android", "production", "approved")


def test_provision_native_app_registrations_a_second_run_creates_nothing(settings):
    settings.DEVICE_ATTESTATION_APPS = {"android": {"org.spaceworks.app": {"environments": ["production"]}}}
    out("provision_native_app_registrations")
    first = NativeAppRegistration.objects.values().get()
    assert out("provision_native_app_registrations") == "created=0 already_present=1\n"
    assert NativeAppRegistration.objects.values().get() == first


def test_configure_social_auth_sets_the_web_id_and_a_second_identical_run_changes_nothing():
    assert "Google sign-in configured" in out("configure_social_auth", google_web_client_id=" web-1 ")
    stored = PlatformSocialAuthSettings.objects.values().get(pk=1)
    assert stored["google_web_client_id"] == "web-1"
    assert "Google sign-in configured" in out("configure_social_auth", google_web_client_id="web-1")
    again = PlatformSocialAuthSettings.objects.values().get(pk=1)
    assert {k: v for k, v in again.items() if k != "updated_at"} == {k: v for k, v in stored.items() if k != "updated_at"}


def test_login_security_allow_adds_one_rule_and_allowing_again_keeps_one_row():
    owner = User.objects.create_user(username="gm2b-ls-root", password=PASSWORD, account_kind="platform",
                                     role=User.Role.SUPERADMIN, is_superuser=True, is_staff=True)
    assert out("login_security", allow="203.0.113.0/24", note="office") == "Allowed 203.0.113.0/24.\n"
    rule = IPAccessRule.objects.get()
    assert (rule.cidr, rule.action, rule.created_by_id, rule.note) == ("203.0.113.0/24", "allow", owner.pk, "office")
    assert out("login_security", allow="203.0.113.0/24", note="office") == "Allowed 203.0.113.0/24.\n"
    assert IPAccessRule.objects.count() == 1 and IPAccessRule.objects.get().pk == rule.pk
    saved = AuditLog.objects.filter(action="platform.ip_rule_saved")
    assert [row.meta["created"] for row in saved.order_by("pk")] == [True, False]


def test_login_security_unblock_lifts_a_block_and_a_second_unblock_lifts_none():
    IPAutoBlock.objects.create(network="198.51.100.0/24", ip_key="k" * 64,
                               blocked_until=timezone.now() + timezone.timedelta(hours=1))
    assert out("login_security", unblock="all") == "Unblocked 1 address(es).\n"
    assert not IPAutoBlock.objects.exists()
    assert out("login_security", unblock="all") == "Unblocked 0 address(es).\n"
    assert AuditLog.objects.filter(action="auth.ip_unblocked").count() == 1


def test_reset_mfa_a_second_reset_leaves_the_person_with_no_factor_and_an_unknown_name_is_refused():
    space = Makerspace.objects.create(name="Gm2b reset", slug="gm2b-reset")
    target = make_staff(space, username="gm2b-reset-target", password=PASSWORD, role_slug="inventory_manager")
    enrolled(target, recovery_digests=["d1"])
    WebAuthnCredential.objects.create(user=target, credential_id="gm2b-pk", public_key=b"k", rp_id="localhost")
    line = "Two-step sign-in reset for gm2b-reset-target; every session ended.\n"
    assert out("reset_mfa", "gm2b-reset-target", reason="Lost the phone") == line
    assert out("reset_mfa", "gm2b-reset-target", reason="Lost the phone") == line
    mfa = UserMFA.objects.get(user=target)
    assert (mfa.enabled_at, mfa.secret, mfa.recovery_digests) == (None, "", [])
    assert not WebAuthnCredential.objects.filter(user=target).exists()
    with pytest.raises(CommandError, match="No personal account has that username"):
        out("reset_mfa", "gm2b-nobody", reason="Lost the phone")


def test_staff_mfa_readiness_is_read_only_and_a_second_run_prints_the_same_report():
    space = Makerspace.objects.create(name="Gm2b ready", slug="gm2b-ready")
    make_staff(space, username="gm2b-ready-not", password=PASSWORD, role_slug="inventory_manager")
    before_audit, before_mfa = AuditLog.objects.count(), UserMFA.objects.count()
    first = out("staff_mfa_readiness")
    assert "gm2b-ready-not" in first and first.splitlines()[-1].endswith("staff row(s) without a second factor.")
    assert out("staff_mfa_readiness") == first
    assert (AuditLog.objects.count(), UserMFA.objects.count()) == (before_audit, before_mfa)


def test_api_client_enforcement_report_lists_a_legacy_client_and_a_second_run_is_identical():
    client, _secret = ApiClient.issue(label="Legacy", allowed_origins=["https://legacy.example"], scopes=["legacy:v1"])
    first = out("api_client_enforcement_report")
    lines = first.splitlines()
    assert lines[:3] == ["API client enforcement readiness", "total_clients=1", "legacy:v1=1"]
    assert f"  client_id={client.client_id} label=Legacy" in lines
    assert "no_allowed_origins=0" in lines and "unknown_scopes=0" in lines
    assert out("api_client_enforcement_report") == first
    assert ApiClient.objects.count() == 1


def test_analytics_sync_command_reports_unchanged_then_a_forced_rebuild():
    assert out("analytics_sync").startswith("analytics sync: unchanged")
    assert out("analytics_sync", force=True).startswith("analytics sync: synced")
    assert out("analytics_sync").startswith("analytics sync: unchanged")

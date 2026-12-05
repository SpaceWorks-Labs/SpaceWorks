"""GAP-MEMBER2B (decisions 1169, 1172): the /control/ list actions of accounts, apiclients, axes, oauth2_provider
and integrations, driven over HTTP with real rows.

* roles: anonymous is redirected to the control login (302), every authenticated non-superuser (a plain member, a
  Space Manager) is answered exactly 403 by the control gate, and nothing changes in any table;
* allowed/refused rows: the superadmin's accepted rows change, the rows the action must refuse or skip stay as they were.

The apiclients, email-retry and delivery-requeue actions already have reviewed row tests (cited from the matrix).
"""
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts import pii_access
from apps.accounts.models import IPAutoBlock, PlatformPiiAccessGrant, User
from apps.accounts.models_mfa import UserMFA
from apps.accounts.reauthentication_control import CONTROL_AUTHORITY_MODELS
from apps.audit.models import AuditLog
from apps.integrations.models import EmailLog, NotificationDeliveryLog
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import make_staff
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.reauth_helpers import force_recent_control_login

pytestmark = pytest.mark.django_db
PASSWORD = "Gm2b control password 19!"
REASON = "Investigating a disputed loan for the space"


@pytest.fixture(autouse=True)
def keys(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()


def _root(name="gm2b-root"):
    return User.objects.create_user(username=name, password=PASSWORD, account_kind="platform",
                                    role=User.Role.SUPERADMIN, is_superuser=True, is_staff=True)


def _control(user):
    client = Client()
    force_recent_control_login(client, user)
    return client


def _post(client, model_label, action, pks, **extra):
    app, model = model_label.split(".")
    data = {"action": action, ACTION_CHECKBOX_NAME: [str(pk) for pk in pks], "index": "0",
            "control_confirmed": "yes", **extra}
    return client.post(reverse(f"admin:{app}_{model}_changelist"), data)


def _person(name, **fields):
    return User.objects.create_user(username=name, password=PASSWORD, **fields)


def _block():
    return IPAutoBlock.objects.create(network="203.0.113.0/24", ip_key="b" * 64,
                                      blocked_until=timezone.now() + timedelta(hours=1))


def _world(root):
    """One real row for every action in this file, keyed by the changelist model."""
    from axes.models import AccessAttempt
    from oauth2_provider.models import AccessToken, Application, RefreshToken

    space = Makerspace.objects.create(name="Gm2b control", slug="gm2b-control")
    person = _person("gm2b-person")
    app = Application.objects.create(name="Gm2b app", client_type="confidential", user=person,
                                     authorization_grant_type="authorization-code", redirect_uris="https://app.example/cb")
    access = AccessToken.objects.create(user=person, token="gm2b-access", application=app,
                                        expires=timezone.now() + timedelta(hours=1), scope="account:read")
    refresh = RefreshToken.objects.create(user=person, token="gm2b-refresh", application=app, access_token=access)
    grant = pii_access.open_grant(root, space, REASON)
    attempt = AccessAttempt.objects.create(username="gm2b-person", ip_address="203.0.113.9", user_agent="x",
                                           failures_since_start=1, attempt_time=timezone.now() - timedelta(days=3))
    return {
        "accounts.ipautoblock": ("unblock_selected", _block().pk),
        "accounts.platformpiiaccessgrant": ("close_own_windows", grant.pk),
        "accounts.user": ("restrict_access", person.pk),
        "axes.accessattempt": ("cleanup_expired_attempts", attempt.pk),
        "oauth2_provider.accesstoken": ("revoke_tokens", access.pk),
        "oauth2_provider.refreshtoken": ("revoke_tokens", refresh.pk),
        "integrations.emaillog": ("retry_selected", EmailLog.objects.create(
            to_email="gm2b@example.com", subject="x", text_body="x", status=EmailLog.Status.FAILED, error="down").pk),
        "integrations.notificationdeliverylog": ("requeue_failed_deliveries", NotificationDeliveryLog.objects.create(
            makerspace=space, channel="slack", feature="hardware_requests", event="request.accepted", text_body="x",
            status="failed", error="down", attempts=4).pk),
    }, space


def _tables():
    from axes.models import AccessAttempt
    from oauth2_provider.models import AccessToken, RefreshToken

    models = (IPAutoBlock, PlatformPiiAccessGrant, User, AccessAttempt, AccessToken, RefreshToken, EmailLog,
              NotificationDeliveryLog)
    rows = [list(model.objects.order_by("pk").values()) for model in models]
    audit = AuditLog.objects.exclude(action="rls.capability_used").order_by("pk")  # a bookkeeping row, not a change
    rows.append(list(audit.values_list("pk", "action", "actor_id", "target_id")))
    for row in rows[2]:  # a refused sign-in still stamps the account's last_login; nothing else may move
        row.pop("last_login", None)
    return rows


def test_every_control_action_redirects_anonymous_and_answers_member_and_space_manager_403_with_no_change():
    root = _root()
    world, space = _world(root)
    member = _person("gm2b-member")
    manager = make_staff(space, username="gm2b-manager", password=PASSWORD)
    before = _tables()
    for who in ("anonymous", "member", "manager"):
        for label, (action, pk) in world.items():
            client = Client()  # the control gate ends a refused session, so every post signs in again
            if who != "anonymous":
                client.force_login({"member": member, "manager": manager}[who])
            response = _post(client, label, action, [pk])
            if who == "anonymous":
                assert response.status_code == 302, (label, response.status_code)
                # a POST with no recent proof is sent to re-authenticate, never executed
                expected = ("/mfa/reauth/?next=%2Fcontrol%2F" if label in CONTROL_AUTHORITY_MODELS
                            else "/control/login/?next=/control/")
                assert response["Location"].startswith(expected), (label, response["Location"])
            else:
                assert response.status_code == 403, (who, label, response.status_code)
    assert _tables() == before


def test_unblock_selected_lifts_the_chosen_block_and_a_lifted_block_changes_nothing():
    root = _root()
    chosen, kept = _block(), IPAutoBlock.objects.create(network="198.51.100.0/24", ip_key="c" * 64,
                                                       blocked_until=timezone.now() + timedelta(hours=1))
    client = _control(root)
    assert _post(client, "accounts.ipautoblock", "unblock_selected", [chosen.pk]).status_code == 302
    assert list(IPAutoBlock.objects.values_list("pk", flat=True)) == [kept.pk]
    assert AuditLog.objects.filter(action="auth.ip_unblocked").count() == 1
    assert _post(client, "accounts.ipautoblock", "unblock_selected", [chosen.pk]).status_code == 302
    assert list(IPAutoBlock.objects.values_list("pk", flat=True)) == [kept.pk]
    assert AuditLog.objects.filter(action="auth.ip_unblocked").count() == 1


def test_close_own_windows_closes_only_the_signed_in_superadmins_open_window():
    root, other = _root("gm2b-pii-root"), _root("gm2b-pii-other")
    mine = pii_access.open_grant(root, Makerspace.objects.create(name="Gm2b pii a", slug="gm2b-pii-a"), REASON)
    theirs = pii_access.open_grant(other, Makerspace.objects.create(name="Gm2b pii b", slug="gm2b-pii-b"), REASON)
    assert _post(_control(root), "accounts.platformpiiaccessgrant", "close_own_windows", [mine.pk, theirs.pk]).status_code == 302
    assert PlatformPiiAccessGrant.objects.get(pk=mine.pk).closed_at is not None  # MEMBER-FINISH-A: the model is named so the citation guard sees it
    assert PlatformPiiAccessGrant.objects.get(pk=theirs.pk).closed_at is None
    assert AuditLog.objects.filter(action="platform.pii_access_closed", actor=root).count() == 1
    assert not AuditLog.objects.filter(action="platform.pii_access_closed", actor=other).exists()


def test_disable_and_enable_account_change_one_person_and_refuse_a_platform_account_and_a_pair():
    root = _root()
    one, two = _person("gm2b-one"), _person("gm2b-two")
    client = _control(root)
    ask = _post(client, "accounts.user", "disable_account", [one.pk])
    assert ask.status_code == 200 and User.objects.get(pk=one.pk).is_active
    short = _post(client, "accounts.user", "disable_account", [one.pk], apply="1", reason="x")
    assert short.status_code == 302 and User.objects.get(pk=one.pk).is_active
    assert _post(client, "accounts.user", "disable_account", [root.pk], apply="1", reason="Not allowed").status_code == 302
    assert _post(client, "accounts.user", "disable_account", [one.pk, two.pk], apply="1", reason="Pair").status_code == 302
    assert User.objects.filter(pk__in=[root.pk, one.pk, two.pk], is_active=True).count() == 3
    assert _post(client, "accounts.user", "disable_account", [one.pk], apply="1", reason="Left the space").status_code == 302
    assert [User.objects.get(pk=pk).is_active for pk in (one.pk, two.pk)] == [False, True]
    assert AuditLog.objects.filter(action="account.disabled").count() == 1
    assert _post(client, "accounts.user", "enable_account", [root.pk, one.pk]).status_code == 302
    assert User.objects.get(pk=one.pk).is_active is False
    assert _post(client, "accounts.user", "enable_account", [one.pk]).status_code == 302
    assert User.objects.get(pk=one.pk).is_active is True
    assert AuditLog.objects.filter(action="account.enabled").count() == 1


def test_reset_two_step_clears_one_person_and_refuses_a_pair_and_a_short_reason():
    root = _root()
    one, two = _person("gm2b-mfa-one"), _person("gm2b-mfa-two")
    enrolled(one, recovery_digests=["d1"])
    enrolled(two, recovery_digests=["d2"])
    client = _control(root)
    assert _post(client, "accounts.user", "reset_two_step", [one.pk, two.pk], apply="1", reason="Pair").status_code == 302
    assert _post(client, "accounts.user", "reset_two_step", [one.pk], apply="1", reason="x").status_code == 302
    assert UserMFA.objects.filter(user__in=[one, two], enabled_at__isnull=False).count() == 2
    assert not AuditLog.objects.filter(action="auth.mfa_reset").exists()
    assert _post(client, "accounts.user", "reset_two_step", [one.pk], apply="1", reason="Lost the phone").status_code == 302
    assert UserMFA.objects.get(user=one).enabled_at is None and UserMFA.objects.get(user=two).enabled_at is not None
    assert AuditLog.objects.filter(action="auth.mfa_reset").count() == 1


def test_restrict_and_restore_access_change_the_selected_person_only():
    root = _root()
    one, two = _person("gm2b-res-one"), _person("gm2b-res-two")
    client = _control(root)
    ask = _post(client, "accounts.user", "restrict_access", [one.pk])
    assert ask.status_code == 200 and User.objects.get(pk=one.pk).access_status == "active"
    done = _post(client, "accounts.user", "restrict_access", [one.pk], apply="1", status="suspended", reason="Unreturned tool")
    assert done.status_code == 302
    assert [User.objects.get(pk=pk).access_status for pk in (one.pk, two.pk)] == ["suspended", "active"]
    assert User.objects.get(pk=one.pk).restriction_reason == "Unreturned tool"
    assert AuditLog.objects.filter(action="user.access_restricted").count() == 1
    assert _post(client, "accounts.user", "restore_access", [one.pk]).status_code == 302
    restored = User.objects.get(pk=one.pk)
    assert (restored.access_status, restored.restriction_reason) == ("active", "")
    assert AuditLog.objects.filter(action="user.access_restored").count() == 1


def test_axes_cleanup_removes_the_expired_attempt_and_keeps_a_fresh_one():
    from axes.models import AccessAttempt

    root = _root()
    old = AccessAttempt.objects.create(username="gm2b-old", ip_address="203.0.113.10", user_agent="x",
                                       failures_since_start=1, attempt_time=timezone.now() - timedelta(days=3))
    fresh = AccessAttempt.objects.create(username="gm2b-fresh", ip_address="203.0.113.11", user_agent="x",
                                         failures_since_start=1)
    AccessAttempt.objects.filter(pk=old.pk).update(attempt_time=timezone.now() - timedelta(days=3))  # auto-stamped on create
    from django.contrib.messages import get_messages

    response = _post(_control(root), "axes.accessattempt", "cleanup_expired_attempts", [old.pk, fresh.pk])
    notes = [str(m) for m in get_messages(response.wsgi_request)]
    assert response.status_code == 302, (response.status_code, response.get("Location"))
    assert list(AccessAttempt.objects.values_list("username", flat=True)) == ["gm2b-fresh"], notes


def test_revoke_tokens_removes_the_chosen_access_token_and_revokes_the_chosen_refresh_token():
    from oauth2_provider.models import AccessToken, Application, RefreshToken

    root = _root()
    person = _person("gm2b-tok")
    app = Application.objects.create(name="Gm2b tokens", client_type="confidential", user=person,
                                     authorization_grant_type="authorization-code", redirect_uris="https://app.example/cb")

    def pair(tag):
        access = AccessToken.objects.create(user=person, token=f"a-{tag}", application=app,
                                            expires=timezone.now() + timedelta(hours=1), scope="account:read")
        return access, RefreshToken.objects.create(user=person, token=f"r-{tag}", application=app, access_token=access)

    (a1, r1), (a2, r2) = pair("one"), pair("two")
    client = _control(root)
    assert _post(client, "oauth2_provider.accesstoken", "revoke_tokens", [a1.pk]).status_code == 302
    assert not AccessToken.objects.filter(pk=a1.pk).exists() and AccessToken.objects.filter(pk=a2.pk).exists()
    assert RefreshToken.objects.get(pk=r1.pk).revoked is not None and RefreshToken.objects.get(pk=r2.pk).revoked is None
    assert _post(client, "oauth2_provider.refreshtoken", "revoke_tokens", [r2.pk]).status_code == 302
    assert RefreshToken.objects.get(pk=r2.pk).revoked is not None
    assert not AccessToken.objects.filter(pk=a2.pk).exists()
    revoked_at = RefreshToken.objects.get(pk=r1.pk).revoked
    assert _post(client, "oauth2_provider.accesstoken", "revoke_tokens", [a1.pk]).status_code == 302
    assert RefreshToken.objects.get(pk=r1.pk).revoked == revoked_at

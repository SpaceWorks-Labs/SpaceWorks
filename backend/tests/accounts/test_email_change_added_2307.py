"""PostgreSQL: what was added to an account before its address moved goes when the address comes back."""

from datetime import timedelta

import pytest
from django.contrib.messages import get_messages
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import security_alerts, security_not_me_links
from apps.accounts.models import AccountMergeIntent, SecurityAlert, User, UserMFA, WebAuthnCredential
from apps.accounts.services_password_reset_confirmation import alert_reset
from apps.audit.models import AuditLog
from tests.accounts.login_risk_helpers import mail, person  # noqa: F401
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.test_email_change_2263 import NEW, _change, _not_me, _token
from tests.accounts.test_email_change_undo_2307 import _notices, _set_in_control
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _no_reset_mail(monkeypatch):
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset", lambda *a, **k: None)


def _passkey(user, name, created):
    """Made after the test's own sign-ins, which would ask for the passkey, and dated ``created``."""
    row = WebAuthnCredential.objects.create(user=user, credential_id=f"added-{name}", public_key=b"k", rp_id="localhost")
    WebAuthnCredential.objects.filter(pk=row.pk).update(created_at=created)
    return row


def _preview(token):
    return APIClient().post("/api/v1/auth/security-alerts/not-me", {"token": token, "preview": True}, format="json").data


def _moved_and_reset(user, sent, capture):
    """The address moves to the intruder's mailbox, who then resets the password there."""
    _change(user, sent, capture)
    user.refresh_from_db()
    with capture(execute=True):
        alert_reset(user)
    return _token(sent, "security_email_changed")


def test_a_passkey_added_before_the_change_goes_even_after_a_reset(mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("added-passkey")
    before = timezone.now()
    security_alerts.create(user, "mfa_changed")
    token = _moved_and_reset(user, mail, django_capture_on_commit_callbacks)
    kept, added = _passkey(user, "owners", before - timedelta(days=3)), _passkey(user, "thiefs", before)
    assert _preview(token)["removed"]["passkeys"] == 1
    used = _not_me(token, django_capture_on_commit_callbacks)
    assert used.data["email_restored"] is True and used.data["removed"]["passkeys"] == 1, used.data
    assert list(WebAuthnCredential.objects.filter(user=user).values_list("pk", flat=True)) == [kept.pk] != [added.pk]


def test_an_authenticator_added_before_the_change_goes_too(mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("added-app")
    security_alerts.create(user, "new_device")
    enabled = timezone.now()
    _change(user, mail, django_capture_on_commit_callbacks)  # before the row below, or its sign-in asks for a code
    row, _secret = enrolled(user, recovery_digests=["d1"])
    UserMFA.objects.filter(pk=row.pk).update(enabled_at=enabled)
    user.refresh_from_db()
    alert_reset(user)
    token = _token(mail, "security_email_changed")
    assert _preview(token)["removed"]["authenticator"] is True
    assert _not_me(token, django_capture_on_commit_callbacks).data["removed"]["authenticator"] is True
    row.refresh_from_db()
    assert row.enabled_at is None and row.recovery_digests == []


def test_an_ordinary_reset_still_ends_an_ordinary_alert(mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("added-plain")
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.create(user, "new_device")
    alert_reset(user)
    refused = _not_me(_token(mail, "security_login_new_device"), django_capture_on_commit_callbacks)
    assert refused.status_code == 400 and refused.data["code"] == "security_alert_used"


def test_calendar_links_browsers_and_a_merge_in_progress_end(mail, django_capture_on_commit_callbacks):  # noqa: F811
    from apps.events.models import PersonalCalendarFeed
    from apps.maintenance.models_feed import MaintenanceCalendarFeed
    from apps.notifications.models_browser_alerts import BrowserAlertSubscription

    space, user, other = make_space("added-links"), person("added-links"), person("added-other")
    old = PersonalCalendarFeed.objects.create(makerspace=space, user=user, kind="shifts", token_digest=b"1" * 32, token_hint="1")
    renewed = PersonalCalendarFeed.objects.create(makerspace=space, user=user, kind="combined", token_digest=b"2" * 32, token_hint="2")
    PersonalCalendarFeed.objects.filter(user=user).update(created_at=timezone.now() - timedelta(days=9))
    machines = MaintenanceCalendarFeed.objects.create(makerspace=space, user=user, token_digest=b"3" * 32, token_hint="3")
    MaintenanceCalendarFeed.objects.filter(pk=machines.pk).update(created_at=timezone.now() - timedelta(days=9))
    browser = BrowserAlertSubscription(makerspace=space, user=user, endpoint_sha256="a" * 64, p256dh="a" * 87)
    browser.set_secrets("https://fcm.googleapis.com/x", "auth")
    browser.save()
    merge = AccountMergeIntent.objects.create(survivor=other, source=user, method="credentials", identifier_digest="x",
                                              state="proved", expires_at=timezone.now() + timedelta(minutes=9))
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.create(user, "new_device")
    PersonalCalendarFeed.objects.filter(pk=renewed.pk).update(rotated_at=timezone.now())
    from apps.audit import services as audit
    audit.record(user, "maintenance.feed_rotated", makerspace=space, target=machines)
    token = _token(mail, "security_login_new_device")
    assert (_preview(token)["removed"]["calendar_links"], _preview(token)["removed"]["browser_alerts"]) == (2, 1)
    removed = _not_me(token, django_capture_on_commit_callbacks).data["removed"]
    assert (removed["calendar_links"], removed["browser_alerts"]) == (2, 1)
    for row in (old, renewed, machines, browser, merge):
        row.refresh_from_db()
    assert old.revoked_at is None and renewed.revoked_at and machines.revoked_at and browser.revoked_at
    assert merge.state == "cancelled" and merge.cancelled_at
    assert security_not_me_links.count(user, timezone.now() - timedelta(days=1)) == {
        "calendar_links": 0, "older_calendar_links": 1, "browser_alerts": 0, "staff_invitations": 0, "staff_roles": 0}


def test_an_unproven_old_address_is_told_without_a_link(mail, django_capture_on_commit_callbacks):  # noqa: F811
    from tests.accounts.test_email_change_2263 import CONFIRM, _ask, _signed_in

    user = person("added-unproven")
    client = _signed_in(user, mail)
    _ask(client)
    User.objects.filter(pk=user.pk).update(email_verified_at=None)
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post(CONFIRM, {"token": _token(mail, "security_email_change")}, format="json").status_code == 200
    (note,) = _notices(mail)
    assert note["to_email"] == user.email and "http" not in note["text_body"] and "never confirmed" in note["text_body"]
    assert not SecurityAlert.objects.filter(user=user, kind="email_changed").exists()


def test_an_account_without_an_address_tells_nobody(mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("added-phone")
    User.objects.filter(pk=user.pk).update(email="", email_verified_at=None)
    user.refresh_from_db()
    _change(user, mail, django_capture_on_commit_callbacks)
    assert _notices(mail) == []


def _page_messages(client, user):
    from django.urls import reverse

    page = client.get(reverse("admin:accounts_user_change", args=[user.pk]))
    return " ".join(str(item) for item in get_messages(page.wsgi_request)) + page.content.decode()


def test_setting_the_old_address_back_in_control_undoes_all_of_it(
        client, mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("added-control")
    old = user.email
    before = timezone.now()
    security_alerts.create(user, "mfa_changed")
    _moved_and_reset(user, mail, django_capture_on_commit_callbacks)
    _passkey(user, "control", before)
    root = _set_in_control(client, user, old, django_capture_on_commit_callbacks)
    assert not WebAuthnCredential.objects.filter(user=user).exists() and not user.has_usable_password()
    assert "new passkeys" in _page_messages(client, user)
    meta = AuditLog.objects.get(action="auth.email_changed", actor=root).meta
    assert meta["removed"]["passkeys"] == 1


def test_another_address_in_control_removes_nothing_and_reminds(
        client, mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("added-elsewhere")
    before = timezone.now()
    security_alerts.create(user, "mfa_changed")
    _change(user, mail, django_capture_on_commit_callbacks)
    _passkey(user, "elsewhere", before)
    user.refresh_from_db()
    assert user.email == NEW
    _set_in_control(client, user, "third@example.test", django_capture_on_commit_callbacks)
    assert WebAuthnCredential.objects.filter(user=user).count() == 1 and user.has_usable_password()
    assert "two-step sign-in too" in _page_messages(client, user)

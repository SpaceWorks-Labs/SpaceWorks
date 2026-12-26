"""Decision 2307 (PostgreSQL): which undo link still works after an address moved on, and who is told."""

import pytest
from django.forms import MultiWidget
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import SecurityAlert, User
from apps.accounts.pii_access import open_person_grant
from apps.audit.models import AuditLog
from tests.accounts.login_risk_helpers import mail, person  # noqa: F401
from tests.accounts.mfa_helpers import force_mfa_login
from tests.accounts.test_email_change_2263 import NEW, _change, _not_me, _token
from tests.accounts.test_reauthentication_control_links import PASSWORD, verify_control

pytestmark = pytest.mark.django_db


def _notices(sent):
    return [m for m in sent if m["event"] == "security_email_notice"]


def _posted(form):
    """What a browser sends for ``form`` as it is shown; a split date and time has a name of its own for each part."""
    data = {}
    for bound in form:
        value = bound.value()
        if value is None or value is False:  # 0 is a value: the counts of an inline form set
            continue
        parts = bound.field.widget.get_context(bound.html_name, value, {})["widget"].get("subwidgets")
        if isinstance(bound.field.widget, MultiWidget):
            data.update({part["name"]: part["value"] or "" for part in parts})
        else:
            data[bound.html_name] = "on" if value is True else value
    return data


def _set_in_control(client, user, address, capture):
    root = User.objects.create_superuser(username="undo-root", password=PASSWORD)
    force_mfa_login(client, root)
    verify_control(client, root)
    url = reverse("admin:accounts_user_change", args=[user.pk])
    open_person_grant(root, user, "Checking a changed address with its owner")  # the address is masked without it
    page = client.get(url)
    assert page.status_code == 200
    forms = [page.context["adminform"].form]
    for item in page.context["inline_admin_formsets"]:
        forms += [item.formset.management_form, *item.formset.forms]
    data = {}
    for form in forms:
        data.update(_posted(form))
    data["email"] = address
    with capture(execute=True):
        saved = client.post(url, data)
    assert saved.status_code == 302, saved.context["adminform"].form.errors
    user.refresh_from_db()
    assert user.email == address
    return root


def test_going_back_ends_the_link_of_the_address_left_behind(mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("undo-back")
    old = user.email
    _change(user, mail, django_capture_on_commit_callbacks)
    first = _token(mail, "security_email_changed")
    user.refresh_from_db()
    _change(user, mail, django_capture_on_commit_callbacks, old)
    user.refresh_from_db()
    assert user.email == old
    assert not SecurityAlert.objects.filter(user=user, used_at__isnull=True).exclude(previous_email="").exists()
    assert not SecurityAlert.objects.filter(user=user, previous_email=NEW).exists()
    (note,) = _notices(mail)
    assert note["to_email"] == NEW and "#" not in note["text_body"] and "http" not in note["text_body"]
    refused = _not_me(first, django_capture_on_commit_callbacks)
    assert refused.status_code == 400 and refused.data["code"] == "security_alert_used"


def test_going_back_part_of_the_way_keeps_the_earliest_link(mail, django_capture_on_commit_callbacks, monkeypatch):  # noqa: F811
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset", lambda *a, **k: None)
    user = person("undo-part")
    old = user.email
    _change(user, mail, django_capture_on_commit_callbacks)
    first = _token(mail, "security_email_changed")
    for address in ("third@example.test", NEW):
        user.refresh_from_db()
        _change(user, mail, django_capture_on_commit_callbacks, address)
    assert _not_me(first, django_capture_on_commit_callbacks).data["email_restored"] is True
    user.refresh_from_db()
    assert user.email == old


def test_a_change_in_control_ends_every_link_and_session(client, mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("undo-control")
    old, links = user.email, []
    for address in (NEW, "third@example.test"):
        user.refresh_from_db()
        _change(user, mail, django_capture_on_commit_callbacks, address)
        links.append(_token(mail, "security_email_changed"))
    user.refresh_from_db()
    generation = user.credential_generation
    root = _set_in_control(client, user, old, django_capture_on_commit_callbacks)
    assert user.credential_generation == generation + 1
    for link in links:
        assert _not_me(link, django_capture_on_commit_callbacks).status_code == 400
    assert not SecurityAlert.objects.filter(user=user, used_at__isnull=True).exists()
    assert [m["to_email"] for m in _notices(mail)] == ["third@example.test", old]
    assert all("http" not in m["text_body"] for m in _notices(mail))
    row = AuditLog.objects.get(action="auth.email_changed", actor=root)
    assert row.target_id == str(user.pk) and row.meta["via"] == "control" and old not in str(row.meta)


@pytest.mark.parametrize("password_on", [True, False])
def test_an_alert_older_than_the_change_brings_the_address_back_first(
        mail, django_capture_on_commit_callbacks, monkeypatch, password_on):  # noqa: F811
    from apps.accounts import security_alerts, security_sign_in_link

    resets = []
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset",
                        lambda email, **kw: resets.append(email))
    monkeypatch.setattr(security_sign_in_link, "needed", lambda user, found: not password_on)
    user = person("undo-older")
    old = user.email
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.new_device(user)
    older = _token(mail, "security_login_new_device")
    _change(user, mail, django_capture_on_commit_callbacks)
    undo = _token(mail, "security_email_changed")
    preview = APIClient().post("/api/v1/auth/security-alerts/not-me", {"token": older, "preview": True}, format="json")
    assert preview.data["email_restored"] is True
    used = _not_me(older, django_capture_on_commit_callbacks)
    assert used.status_code == 200 and used.data["email_restored"] is True, used.data
    user.refresh_from_db()
    assert user.email == old
    links = [m["to_email"] for m in mail if m["event"] == "security_sign_in_link"]
    assert (resets, links) == (([old], []) if password_on else ([], [old]))
    assert _not_me(undo, django_capture_on_commit_callbacks).status_code == 400


def test_an_alert_newer_than_the_change_leaves_the_undo_link_alive(
        mail, django_capture_on_commit_callbacks, monkeypatch):  # noqa: F811
    from apps.accounts import security_alerts

    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset", lambda *a, **k: None)
    user = person("undo-newer")
    _change(user, mail, django_capture_on_commit_callbacks)
    user.refresh_from_db()
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.new_device(user)
    used = _not_me(_token(mail, "security_login_new_device"), django_capture_on_commit_callbacks)
    assert used.data["email_restored"] is None
    user.refresh_from_db()
    assert user.email == NEW
    assert SecurityAlert.objects.filter(user=user, kind="email_changed", used_at__isnull=True).count() == 1


def test_an_undo_tells_the_address_it_removes_once_without_a_link(
        mail, django_capture_on_commit_callbacks, monkeypatch):  # noqa: F811
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset", lambda *a, **k: None)
    user = person("undo-tells")
    _change(user, mail, django_capture_on_commit_callbacks)
    assert _not_me(_token(mail, "security_email_changed"), django_capture_on_commit_callbacks).status_code == 200
    (note,) = _notices(mail)
    assert note["to_email"] == NEW and "http" not in note["text_body"]
    assert "contact the platform administrator at once" in note["text_body"]
    assert AuditLog.objects.filter(action="auth.email_change_undone", actor=user).count() == 1


def test_the_session_payload_says_how_long_an_undo_is_possible(mail, settings):  # noqa: F811
    from tests.accounts.test_email_change_2263 import _signed_in

    settings.SECURITY_ALERT_LINK_TTL_DAYS = 9
    assert _signed_in(person("undo-days"), mail).get("/api/v1/auth/me").data["email_undo_days"] == 9


def test_a_changed_address_reaches_the_other_confirmed_media(monkeypatch):
    from apps.accounts import security_alerts
    from apps.integrations import security_purpose
    from apps.integrations.models_contract import NotificationEnvelope
    from tests.return_helpers import make_space

    space, user = make_space("undo-media"), person("undo-media")
    monkeypatch.setattr(security_purpose, "media_tenant_ids", lambda user_id: {space.pk})
    alert = security_alerts.email_changed(user, user.email)
    envelope = NotificationEnvelope.objects.get(source_kind=security_purpose.ALERT_SOURCE, source_id=str(alert.pk))
    assert security_purpose.eligible(envelope) and not security_purpose.mailbox_attempted(envelope)
    moved = security_alerts.email_moved(user)
    envelope = NotificationEnvelope.objects.get(source_kind=security_purpose.ALERT_SOURCE, source_id=str(moved.pk))
    assert security_purpose.eligible(envelope) and security_purpose.mailbox_attempted(envelope)


def test_an_account_without_a_confirmed_address_gets_one_alert(mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("undo-phone-only")
    User.objects.filter(pk=user.pk).update(email="", email_verified_at=None)
    user.refresh_from_db()
    _change(user, mail, django_capture_on_commit_callbacks)
    assert list(SecurityAlert.objects.filter(user=user).exclude(kind="new_device").values_list("kind", flat=True)) == ["mfa_changed"]
    assert len([m for m in mail if m["event"] == "security_mfa_changed"]) == 1


def _undo_preview(token):
    return APIClient().post("/api/v1/auth/security-alerts/not-me", {"token": token, "preview": True}, format="json").data


@pytest.mark.parametrize("walk_in", [True, False])
def test_a_record_that_never_confirmed_the_address_does_not_stop_the_undo(
        mail, django_capture_on_commit_callbacks, monkeypatch, walk_in):  # noqa: F811
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset", lambda *a, **k: None)
    user = person("undo-unproven")
    old = user.email
    _change(user, mail, django_capture_on_commit_callbacks)
    holder = User.objects.create_user(username="undo-desk", email=old, is_walk_in=walk_in)
    token = _token(mail, "security_email_changed")
    assert _undo_preview(token)["email_restored"] is True
    assert _not_me(token, django_capture_on_commit_callbacks).data["email_restored"] is True
    user.refresh_from_db()
    holder.refresh_from_db()
    assert user.email == old and holder.is_active
    # The address on a walk-in is a contact and stays; any other account gives it up, audited without the address.
    assert holder.email == (old if walk_in else "")
    rows = AuditLog.objects.filter(action="auth.email_given_up", target_id=str(holder.pk))
    assert rows.count() == (0 if walk_in else 1) and old not in str(list(rows.values_list("meta", flat=True)))


@pytest.mark.django_db(transaction=True)  # the answer says what the mail sent after the commit became
def test_a_confirmed_holder_keeps_it_and_the_old_mailbox_gets_the_way_in(
        mail, django_capture_on_commit_callbacks):  # noqa: F811
    from django.utils import timezone

    user = person("undo-taken")
    old = user.email
    User.objects.filter(pk=user.pk).update(self_registered_at=timezone.now())
    _change(user, mail, django_capture_on_commit_callbacks)
    User.objects.create_user(username="undo-owner", email=old, email_verified_at=timezone.now())
    token = _token(mail, "security_email_changed")
    planned = _undo_preview(token)
    assert planned["email_restored"] is False and planned["sign_in_link"] is True
    used = _not_me(token, django_capture_on_commit_callbacks)
    assert used.data["email_restored"] is False and used.data["sign_in_link"] == "sent"
    with django_capture_on_commit_callbacks(execute=True):
        again = APIClient().post("/api/v1/auth/security-alerts/not-me", {"token": token, "resend_link": True}, format="json")
    assert again.data["sign_in_link"] == "sent"
    links = [m for m in mail if m["event"] == "security_sign_in_link"]
    assert [m["to_email"] for m in links] == [old, old]
    browser = APIClient(HTTP_ORIGIN="http://localhost:5173")
    raw = links[-1]["text_body"].split("#signin=", 1)[1].split()[0]
    signed_in = browser.post("/api/v1/auth/security-alerts/sign-in", {"sign_in_token": raw}, format="json")
    assert signed_in.status_code == 200, signed_in.data
    browser.credentials(HTTP_AUTHORIZATION=f"Bearer {signed_in.data['access']}")
    me = browser.get("/api/v1/auth/me")
    assert me.status_code == 200 and me.data["session_authority"] == "member"
    # The mailbox was just proved, so the person can ask for a new address at once.
    assert browser.post("/api/v1/auth/email-change", {"email": "fresh@example.test"}, format="json").status_code == 200

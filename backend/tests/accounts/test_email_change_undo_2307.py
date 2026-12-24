"""Decision 2307 (PostgreSQL): which undo link still works after an address moved on, and who is told."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import SecurityAlert, User
from apps.audit.models import AuditLog
from tests.accounts.login_risk_helpers import mail, person  # noqa: F401
from tests.accounts.mfa_helpers import force_mfa_login
from tests.accounts.test_email_change_2263 import NEW, _change, _not_me, _token
from tests.accounts.test_reauthentication_control_links import PASSWORD, verify_control

pytestmark = pytest.mark.django_db


def _notices(sent):
    return [m for m in sent if m["event"] == "security_email_notice"]


def _set_in_control(client, user, address, capture):
    root = User.objects.create_superuser(username="undo-root", password=PASSWORD)
    force_mfa_login(client, root)
    verify_control(client, root)
    url = reverse("admin:accounts_user_change", args=[user.pk])
    page = client.get(url)
    assert page.status_code == 200
    forms = [page.context["adminform"].form]
    for item in page.context["inline_admin_formsets"]:
        forms += [item.formset.management_form, *item.formset.forms]
    data = {}
    for form in forms:
        for bound in form:
            value = bound.value()
            if value not in (None, False):
                data[bound.html_name] = "on" if value is True else value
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

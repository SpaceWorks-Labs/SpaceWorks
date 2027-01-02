"""Decision 2263d end to end (PostgreSQL): change one's own address, and undo it from the old one."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import security_alerts
from apps.accounts.models import SecurityAlert, User
from apps.audit.models import AuditLog
from tests.accounts.login_risk_helpers import ORIGIN, PASSWORD, mail, person, sign_in  # noqa: F401

pytestmark = pytest.mark.django_db
ASK = "/api/v1/auth/email-change"
CONFIRM = "/api/v1/auth/email-change/confirm"
NOT_ME = "/api/v1/auth/security-alerts/not-me"
NEW = "brand-new@example.test"


def _signed_in(user, sent, *, proved=True):
    client = APIClient()
    answer = sign_in(client, user, sent)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {answer.data['access']}")
    if proved:
        assert client.post("/api/v1/auth/reauth", {"password": PASSWORD}, format="json").status_code == 200
    return client


def _token(sent, event):
    return [m for m in sent if m["event"] == event][-1]["text_body"].split("#token=", 1)[1].split()[0]


def _ask(client, address=NEW):
    return client.post(ASK, {"email": address}, format="json")


def _change(user, sent, capture, address=NEW):
    client = _signed_in(user, sent)
    assert _ask(client, address).status_code == 200
    with capture(execute=True):
        done = client.post(CONFIRM, {"token": _token(sent, "security_email_change")}, format="json")
    assert done.status_code == 200, done.data
    return client


def _not_me(token, capture):
    with capture(execute=True):
        return APIClient().post(NOT_ME, {"token": token}, format="json", HTTP_ORIGIN=ORIGIN)


def test_it_needs_a_recent_sign_in(mail):  # noqa: F811
    refused = _ask(_signed_in(person("ec-stale"), mail, proved=False))
    assert refused.status_code == 403 and refused.data["code"] == "recent_reauth_required"
    assert not [m for m in mail if m["event"] == "security_email_change"]
    assert APIClient().post(ASK, {"email": NEW}, format="json").status_code == 401
    assert APIClient().post(CONFIRM, {"token": "x"}, format="json").status_code == 401


def test_the_address_moves_on_confirmation_and_every_session_ends(mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("ec-moves")
    old, client = user.email, None
    client = _change(user, mail, django_capture_on_commit_callbacks)
    user.refresh_from_db()
    assert user.email == NEW and user.email_verified_at is not None
    assert client.get("/api/v1/auth/me").status_code == 401
    alert = [m for m in mail if m["event"] == "security_email_changed"]
    assert [m["to_email"] for m in alert] == [old]
    assert AuditLog.objects.filter(action="auth.email_changed", actor=user).exists()
    assert NEW not in str(list(AuditLog.objects.values_list("meta", flat=True)))


def test_the_link_works_once_and_only_for_who_asked(mail, django_capture_on_commit_callbacks):  # noqa: F811
    user, other = person("ec-once"), person("ec-other")
    assert _ask(_signed_in(user, mail)).status_code == 200
    token = _token(mail, "security_email_change")
    stranger = _signed_in(other, mail).post(CONFIRM, {"token": token}, format="json")
    assert stranger.status_code == 400 and stranger.data["code"] == "email_change_link_invalid"
    assert _signed_in(user, mail).post(CONFIRM, {"token": token}, format="json").status_code == 200
    again = _signed_in(user, mail).post(CONFIRM, {"token": token}, format="json")
    assert again.status_code == 400 and again.data["code"] == "email_change_link_invalid"


def test_a_taken_address_answers_the_same(mail):  # noqa: F811
    holder, client = person("ec-holder"), _signed_in(person("ec-asks"), mail)
    free, taken = _ask(client), _ask(client, holder.email.upper())
    assert (free.status_code, free.data) == (taken.status_code, taken.data)
    notes = [m for m in mail if m["event"] == "security_email_change"]
    assert [m["to_email"] for m in notes] == [NEW, holder.email]
    assert "#token=" not in notes[1]["text_body"]


def test_an_address_taken_meanwhile_changes_nothing(mail):  # noqa: F811
    user = person("ec-race")
    client = _signed_in(user, mail)
    _ask(client)
    late = person("ec-late")
    User.objects.filter(pk=late.pk).update(email=NEW)
    refused = client.post(CONFIRM, {"token": _token(mail, "security_email_change")}, format="json")
    assert refused.status_code == 400 and refused.data["code"] == "email_change_link_invalid"
    user.refresh_from_db()
    assert user.email == "ec-race@example.test" and client.get("/api/v1/auth/me").status_code == 200


def test_an_unproven_old_address_gets_no_link(mail, django_capture_on_commit_callbacks):  # noqa: F811
    user = person("ec-unproven")
    client = _signed_in(user, mail)
    _ask(client)
    User.objects.filter(pk=user.pk).update(email_verified_at=None)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(CONFIRM, {"token": _token(mail, "security_email_change")}, format="json")
    assert not SecurityAlert.objects.filter(user=user, kind="email_changed").exists()


def test_the_old_address_brings_itself_back_even_after_a_reset_at_the_new_one(
        mail, django_capture_on_commit_callbacks, monkeypatch):  # noqa: F811
    from apps.accounts.services_password_reset_confirmation import alert_reset

    resets = []
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset",
                        lambda email, **kw: resets.append(email))
    user = person("ec-taken-over")
    old = user.email
    _change(user, mail, django_capture_on_commit_callbacks)
    token = _token(mail, "security_email_changed")
    user.refresh_from_db()
    alert_reset(user)  # the intruder resets the password at their own address
    with django_capture_on_commit_callbacks(execute=True):
        security_alerts.create(user, "new_device")
    assert _not_me(_token(mail, "security_login_new_device"), django_capture_on_commit_callbacks).status_code == 200

    used = _not_me(token, django_capture_on_commit_callbacks)
    assert used.status_code == 200 and used.data["email_restored"] is True, used.data
    user.refresh_from_db()
    assert user.email == old and user.email_verified_at and not user.has_usable_password()
    assert resets[-1] == old


def test_a_second_change_cannot_outlive_the_first_owners_link(mail, django_capture_on_commit_callbacks, monkeypatch):  # noqa: F811
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset", lambda *a, **k: None)
    user = person("ec-chain")
    old = user.email
    _change(user, mail, django_capture_on_commit_callbacks)
    first = _token(mail, "security_email_changed")
    user.refresh_from_db()
    _change(user, mail, django_capture_on_commit_callbacks, "third@example.test")
    second = _token(mail, "security_email_changed")
    assert _not_me(second, django_capture_on_commit_callbacks).data["email_restored"] is True
    assert _not_me(first, django_capture_on_commit_callbacks).data["email_restored"] is True
    user.refresh_from_db()
    assert user.email == old
    assert not SecurityAlert.objects.filter(user=user, used_at__isnull=True).exists()


@pytest.mark.django_db(transaction=True)  # the answer says what the mail sent after the commit became
@pytest.mark.parametrize("proved", [True, False])
def test_someone_else_on_the_old_address(mail, django_capture_on_commit_callbacks, monkeypatch, proved):  # noqa: F811
    resets = []
    monkeypatch.setattr("apps.accounts.services_password_reset.request_password_reset",
                        lambda email, **kw: resets.append(email))
    user = person(f"ec-squat-{proved}".lower())
    old = user.email
    _change(user, mail, django_capture_on_commit_callbacks)
    squatter = User.objects.create_user(username="ec-squatter", email=old, password=PASSWORD,
                                        self_registered_at=timezone.now(),
                                        email_verified_at=timezone.now() if proved else None)
    used = _not_me(_token(mail, "security_email_changed"), django_capture_on_commit_callbacks)
    user.refresh_from_db()
    squatter.refresh_from_db()
    if proved:  # that person proved the address: it stays theirs, and the intruder's one is dropped too
        assert used.data["email_restored"] is False and user.email == "" and resets == []
        assert used.data["sign_in_link"] == "sent" and used.data["password_reset_requested"] is False
        assert [m["to_email"] for m in mail if m["event"] == "security_sign_in_link"] == [old]
        assert squatter.email == old
    else:  # an unproven sign-up cannot hold the address against its owner
        assert used.data["email_restored"] is True and user.email == old and resets == [old]
        assert squatter.email == "" and squatter.is_active is False


def test_confirming_needs_the_persons_session_but_no_second_proof(mail, monkeypatch):  # noqa: F811
    """The proof was given with the request; the link itself proves the new mailbox (journeys-leads-r2 F6)."""
    from datetime import timedelta

    from apps.accounts import reauthentication

    user = person("ec-late-confirm")
    client = _signed_in(user, mail)
    _ask(client)
    now = timezone.now()
    monkeypatch.setattr(reauthentication, "timezone", type("Later", (), {
        "now": staticmethod(lambda: now + timedelta(minutes=30))}))
    assert _ask(client, "other@example.test").data["code"] == "recent_reauth_required"
    assert client.post(CONFIRM, {"token": _token(mail, "security_email_change")}, format="json").status_code == 200

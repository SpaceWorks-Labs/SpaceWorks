"""Decision 2263d without a database: the link, the two mails and the routes' classes."""

from types import SimpleNamespace

import pytest
from django.core import signing
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from apps.accounts import email_change, email_change_mail, security_alerts
from apps.accounts.login_security_contract import ALERT_EMAIL_CHANGED, ALERT_KINDS
from apps.accounts.models import User

NEW = "new@example.test"


@pytest.fixture
def asked(monkeypatch, settings):
    """Every mail and audit row a request makes; ``asked.holder`` is who has the new address."""
    settings.PUBLIC_APP_BASE_URL = "https://app.example.test"
    seen = SimpleNamespace(mails=[], audits=[], holder=None)
    monkeypatch.setattr(email_change, "is_anonymous_requester", lambda user: False)
    monkeypatch.setattr(email_change, "_holder", lambda user, address: seen.holder)
    monkeypatch.setattr(email_change, "_self_registration_is_releasable", lambda holder, now: holder.stale)
    monkeypatch.setattr(email_change, "reserve_platform_otp_quota", lambda: True)
    monkeypatch.setattr(email_change.audit_events, "record_auth_event",
                        lambda actor, action, **kw: seen.audits.append((action, kw["meta"])))
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kw: seen.mails.append(kw) or SimpleNamespace(status="sent"))
    return seen


def _user(**changes):
    values = {"pk": 7, "username": "u", "email": "old@example.test", "password": "hash", "credential_generation": 3,
              "account_kind": "member"}
    return User(**{**values, **changes})


def _token(mail):
    return mail["text_body"].split("#token=", 1)[1].split()[0]


def test_the_link_goes_to_the_new_address_only_and_names_nobody(asked):
    user = _user(display_name="Buy now at evil.example")
    email_change.request_change(user, " NEW@example.test ")
    (mail,) = asked.mails
    assert mail["to_email"] == NEW and mail["persist_body"] is False and mail["makerspace"] is None
    assert mail["recipient_id"] == user.pk  # deleting the asking account clears this log row too
    assert "https://app.example.test/security/email#token=" in mail["html_body"]
    assert "evil.example" not in mail["text_body"] + mail["html_body"]
    assert user.email == "old@example.test"
    assert NEW not in str(asked.audits)


def test_a_taken_address_gets_a_note_and_the_caller_cannot_tell(asked):
    free = email_change.request_change(_user(), NEW)
    asked.holder = SimpleNamespace(stale=False, email_verified_at=timezone.now())
    taken = email_change.request_change(_user(), NEW)
    link, note = asked.mails
    assert free == taken and asked.audits[0] == asked.audits[1]
    assert {key: link[key] for key in ("to_email", "subject", "event")} == {
        key: note[key] for key in ("to_email", "subject", "event")}
    assert "#token=" in link["text_body"] and "#token=" not in note["text_body"] + note["html_body"]
    assert "already belongs to another account" in note["text_body"]


def test_an_abandoned_sign_up_does_not_keep_the_address(asked):
    asked.holder = SimpleNamespace(stale=True)
    email_change.request_change(_user(), NEW)
    assert "#token=" in asked.mails[0]["text_body"]


@pytest.mark.parametrize("changes", [{"account_kind": "platform"}, {"is_walk_in": True}, {"account_kind": "staff"}])
def test_only_a_persons_own_account_can_change_its_address(asked, changes):
    with pytest.raises(email_change.PermissionDenied):
        email_change.request_change(_user(**changes), NEW)
    assert asked.mails == []


def test_without_mail_nothing_is_promised(asked, monkeypatch):
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: False)
    with pytest.raises(email_change.EmailChangeUnavailable):
        email_change.request_change(_user(), NEW)
    assert asked.audits == []


def test_a_link_works_for_its_own_account_only_and_not_when_altered_or_old(asked, monkeypatch):
    email_change.request_change(_user(), NEW)
    token = _token(asked.mails[0])
    assert email_change._payload(_user(), token)[0] == NEW
    for user, value in ((_user(pk=8), token), (_user(), token[:-3] + "abc"), (_user(), signing.dumps({"u": 7}))):
        with pytest.raises(email_change.EmailChangeLinkInvalid):
            email_change._payload(user, value)
    monkeypatch.setattr(email_change, "LINK_TTL", -timezone.timedelta(seconds=1))
    with pytest.raises(email_change.EmailChangeLinkInvalid):
        email_change._payload(_user(), token)


@pytest.mark.parametrize("changes", [{"email": NEW}, {"password": "other"}, {"credential_generation": 4}])
def test_the_change_a_new_password_or_signing_out_everywhere_ends_the_link(changes):
    before = email_change._proof(_user(), 3)
    later = _user(**changes)
    assert email_change._proof(later, later.credential_generation) != before
    assert email_change._proof(_user(credential_generation=4), 3) == before


def test_the_old_address_gets_the_alert_and_can_undo_the_change():
    assert ALERT_EMAIL_CHANGED in ALERT_KINDS and security_alerts.EVENTS[ALERT_EMAIL_CHANGED] == "security_email_changed"
    context = {"user": SimpleNamespace(display_name="A", username="a"), "link": "https://x.test/l", "expires_days": 14,
               "alert": SimpleNamespace(sent_at=timezone.now())}
    for suffix in ("txt", "html"):
        body = " ".join(render_to_string(f"email/security_email_changed.{suffix}", context).split())
        assert "brings this address back" in body and "https://x.test/l" in body
        assert "no longer signs you in" not in body  # a linked provider still does
        assert "unlinks your phone number and sign-in providers" in body


@pytest.mark.parametrize("used, spares_earlier", [(None, True), ("", True), ("older@example.test", False)])
def test_only_a_link_that_brings_an_address_back_ends_another_one(monkeypatch, used, spares_earlier):
    from apps.accounts import security_not_me
    from apps.accounts.models import SecurityAlert

    seen = []
    rows = SimpleNamespace(filter=lambda *args, **kw: seen.append(args[0]) or SimpleNamespace(update=lambda **kw: 1))
    monkeypatch.setattr(SecurityAlert, "objects", rows)
    alert = None if used is None else SecurityAlert(pk=5, previous_email=used)
    security_not_me.expire_outstanding(_user(), used=alert)
    plain = Q(previous_email="")
    assert seen == [plain if spares_earlier else plain | Q(pk__gte=5)]


def test_an_address_that_is_already_back_counts_as_restored():
    alert = SimpleNamespace(previous_email="old@example.test")
    assert email_change.restore(_user(), alert) is True


def _broken(**kwargs):
    raise RuntimeError("smtp down")


@pytest.mark.parametrize("failure", ["refused", "raised", "no quota"])
def test_a_mail_that_was_not_accepted_is_said_alike_for_free_and_taken(asked, monkeypatch, failure):
    if failure == "no quota":
        monkeypatch.setattr(email_change, "reserve_platform_otp_quota", lambda: False)
    else:
        monkeypatch.setattr("apps.integrations.dispatch.dispatch_email",
                            _broken if failure == "raised" else lambda **kw: SimpleNamespace(status="failed"))
    answers = []
    for holder in (None, SimpleNamespace(stale=False, email_verified_at=timezone.now())):
        asked.holder = holder
        with pytest.raises(email_change.EmailChangeUnavailable) as refused:
            email_change.request_change(_user(), NEW)
        answers.append((refused.value.status_code, str(refused.value.detail)))
    assert answers[0] == answers[1] and answers[0][0] == 503 and "email_unavailable" in answers[0][1]


def test_a_failing_mail_never_raises(monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", _broken)
    assert email_change_mail.send(_user(), NEW, None, minutes=60) is False


@pytest.mark.parametrize("hours, kept", [(None, 48), (1, 48), (47, 48), (72, 72)])
def test_the_purge_waits_for_the_restore_mail(monkeypatch, hours, kept):
    from datetime import timedelta

    from apps.accounts import security_not_me

    now, saved = timezone.now(), []
    monkeypatch.setattr(User, "save", lambda user, **kw: saved.append(kw["update_fields"]))
    user = User(pk=7, deletion_requested_at=now, deletion_purge_after=hours and now + timedelta(hours=hours))
    security_not_me._keep_for_the_restore(user, now)
    assert user.deletion_purge_after == now + timedelta(hours=kept) and saved == [["deletion_purge_after"]]


@pytest.mark.parametrize("returns, email, promised", [(False, "x@y.test", False), (True, "", True), (None, "", False),
                                                      (None, "x@y.test", True)])
def test_the_page_knows_beforehand_whether_a_mail_can_go_out(monkeypatch, returns, email, promised):
    from datetime import timedelta

    from django.db.models.query import QuerySet

    from apps.accounts import email_change_undo, security_not_me

    user = User(pk=7, username="u", email=email, deletion_requested_at=timezone.now(), is_active=False,
                deletion_purge_after=timezone.now() + timedelta(days=9))
    monkeypatch.setattr("apps.accounts.account_restore.is_anonymous_requester", lambda account: False)
    monkeypatch.setattr(security_not_me, "_payload", lambda token: (4, "nonce"))
    monkeypatch.setattr(security_not_me, "_live", lambda *a, **_more: SimpleNamespace(user_id=7, previous_email="old@y.test"))
    monkeypatch.setattr(QuerySet, "first", lambda rows: user)
    monkeypatch.setattr(email_change_undo, "undo_link", lambda row, **_more: row if returns is not None else None)
    monkeypatch.setattr(email_change, "can_return", lambda account, undo: returns)
    monkeypatch.setattr(security_not_me, "plan", lambda *a, **k: {"passkeys": [], "providers": []})
    monkeypatch.setattr(security_not_me.security_sign_in_link, "needed", lambda account, found: True)
    answer = security_not_me.preview("t")
    assert answer["password_reset_requested"] is promised and answer["sign_in_link"] is False


@pytest.mark.parametrize("fields, link, answer", [
    ({}, False, (False, True)), ({"access_status": "restricted"}, False, (False, True)),
    ({"access_status": "suspended"}, False, (False, True)), ({"access_status": "restricted"}, True, (True, False)),
    ({"is_active": False}, False, (False, False)), ({"is_active": False}, True, (False, False)),
    ({"is_walk_in": True}, False, (False, False)),
])
def test_what_goes_out_follows_whether_the_person_may_come_back(monkeypatch, fields, link, answer):
    from apps.accounts import security_not_me

    monkeypatch.setattr("apps.accounts.principal_guards.is_anonymous_requester", lambda account: False)
    monkeypatch.setattr("apps.accounts.account_restore.is_anonymous_requester", lambda account: False)
    monkeypatch.setattr(security_not_me.security_sign_in_link, "needed", lambda account, found: link)
    user = User(pk=7, username="u", email="x@y.test", **fields)
    assert security_not_me._way_back(user, {}, None, "x@y.test", None) == answer


@pytest.mark.parametrize("fields, allowed", [
    ({}, False), ({"access_status": "restricted"}, False), ({"deletion": True}, True),
    ({"deletion": True, "access_status": "restricted"}, False)])
def test_restoring_a_deleted_account_still_needs_a_clear_one(monkeypatch, fields, allowed):
    from datetime import timedelta

    from apps.accounts.password_reset_context import reset_allowed

    monkeypatch.setattr("apps.accounts.principal_guards.is_anonymous_requester", lambda account: False)
    monkeypatch.setattr("apps.accounts.account_restore.is_anonymous_requester", lambda account: False)
    now, fields = timezone.now(), dict(fields)
    if fields.pop("deletion", False):
        fields.update(deletion_requested_at=now, deletion_purge_after=now + timedelta(days=9))
    user = User(pk=7, username="u", email="x@y.test", is_active=False, **fields)
    assert reset_allowed(user, context="member", now=now) is allowed

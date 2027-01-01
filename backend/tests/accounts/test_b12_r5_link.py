"""Round 5 (decision 2320): the sign-in link after a reset, its retries and mails that never left."""

import smtplib
import socket
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.template.loader import render_to_string
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import mfa_reset, security_alerts, security_sign_in_link
from apps.accounts.models import User
from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.accounts.models_mfa import MFAChallenge
from apps.integrations import delivery_sources, transient_mail
from apps.integrations.mail_providers.delivery import definite_nonacceptance
from apps.integrations.mail_providers.outbox import failed_delivery
from tests.accounts.login_risk_helpers import ORIGIN, mail, person  # noqa: F401
from tests.accounts.mfa_helpers import enrolled

SIGN_IN = "/api/v1/auth/security-alerts/sign-in"


@pytest.mark.parametrize("suffix", ["txt", "html"])
def test_the_reset_mail_carries_the_link_when_there_is_one(suffix):
    context = {"user": SimpleNamespace(display_name="A", username="a"), "link": "https://x.test/l",
               "expires_days": 14, "alert": SimpleNamespace(sent_at=timezone.now()),
               "sign_in_link": "https://x.test/security/not-me#signin=abc"}

    assert "#signin=abc" in render_to_string(f"email/security_mfa_changed.{suffix}", context)


def test_a_platform_account_is_never_held_a_link(monkeypatch):
    made = []
    monkeypatch.setattr("apps.accounts.staff_identity.is_platform", lambda user: True)
    monkeypatch.setattr(security_sign_in_link, "needed", lambda user, found: True)
    monkeypatch.setattr(security_sign_in_link, "create", lambda user, *_rest, **_more: made.append(user))
    security_sign_in_link.hold_for_reset(object())

    assert made == []


def test_a_mail_the_queue_would_not_take_is_recorded_as_never_sent(monkeypatch):
    from apps.integrations import tasks_transient

    seen = {}

    def down(*args):
        raise ConnectionError("broker down")

    monkeypatch.setattr(tasks_transient.deliver_transient_email_task, "delay", down)
    monkeypatch.setattr(transient_mail, "fail_email", lambda *args, **options: seen.update(options))
    transient_mail._publish_email(1, "sealed")

    assert seen["never_left"] is True


def test_the_link_mail_has_its_own_source_and_needs_its_body():
    source = delivery_sources.SOURCES[security_sign_in_link.SOURCE]

    assert source.prepare(SimpleNamespace(text_body="", source_id=1)) is False


def test_one_alert_never_makes_more_than_ten_links(monkeypatch):
    links = [SimpleNamespace(pk=index, consumed_at=None, context={}) for index in range(10)]
    monkeypatch.setattr(security_sign_in_link, "_links", lambda user, alert: links)
    monkeypatch.setattr(security_sign_in_link, "_unchanged", lambda link, user: True)
    monkeypatch.setattr(security_sign_in_link, "_undelivered", lambda found: {link.pk for link in found})

    assert security_sign_in_link.renewable(object(), 1) is False


@pytest.mark.django_db
def test_a_reset_mails_one_link_that_signs_the_person_in(mail, django_capture_on_commit_callbacks):
    policy = PlatformLoginMethods.load()
    policy.password_enabled = False
    policy.save()
    user = person("b12-r5-reset")
    enrolled(user)
    admin = person("b12-r5-admin", account_kind="platform")

    with django_capture_on_commit_callbacks(execute=True):
        mfa_reset.reset(admin, User.objects.get(pk=user.pk), "lost phone")

    links = [item["text_body"].split("#signin=", 1)[1].split()[0] for item in mail
             if "#signin=" in item["text_body"]]
    assert len(links) == 1
    answer = APIClient().post(SIGN_IN, {"sign_in_token": links[0]}, format="json", HTTP_ORIGIN=ORIGIN)
    assert answer.status_code == 200 and answer.data["access"]


@pytest.mark.django_db
def test_a_retry_never_sends_a_link_that_has_ended():
    user = person("b12-r5-retry")
    security_sign_in_link.create(user)
    link = MFAChallenge.objects.get(user=user)
    log = SimpleNamespace(text_body="the link", source_id=link.pk)
    source = delivery_sources.SOURCES[security_sign_in_link.SOURCE]

    assert source.prepare(log) is True
    MFAChallenge.objects.filter(pk=link.pk).update(consumed_at=timezone.now())
    assert source.prepare(log) is False


@pytest.mark.django_db
@pytest.mark.parametrize("failure", ["budget", "refused"])
def test_a_mail_that_never_left_is_free_also_with_encrypted_pii(monkeypatch, settings, failure):
    from apps.integrations.mail_providers import delivery
    from apps.integrations.mail_providers.budget import BudgetDeferred

    user = person("b12-r5-" + failure)
    raw = security_sign_in_link.create(user)
    settings.PII_ENCRYPTION_ENABLED = True
    settings.TRANSIENT_MESSAGES_VIA_CELERY = False
    monkeypatch.setattr("apps.integrations.email.email_enabled", lambda: True)

    tried = []

    def fail(*args, **kwargs):
        tried.append(True)
        if failure == "budget":
            raise BudgetDeferred("email_tick_budget_exhausted")
        raise ConnectionRefusedError("no connection")

    monkeypatch.setattr(delivery, "send", fail)

    security_sign_in_link.send(user, raw)

    links = list(MFAChallenge.objects.filter(user=user))
    assert tried == [True]
    assert security_sign_in_link._undelivered(links) == {links[0].pk}


def _reset(username, capture, *, times=1, confirmed=True):
    policy = PlatformLoginMethods.load()
    policy.password_enabled = False
    policy.save()
    user = person(username)
    enrolled(user)
    admin = person(username + "-admin", account_kind="platform")
    if not confirmed:
        User.objects.filter(pk=user.pk).update(email_verified_at=None)
    for _ in range(times):
        with capture(execute=True):
            mfa_reset.reset(admin, User.objects.get(pk=user.pk), "lost phone")
    return User.objects.get(pk=user.pk)


def _mailed_links(sent):
    return [item["text_body"].split("#signin=", 1)[1].split()[0] for item in sent if "#signin=" in item["text_body"]]


@pytest.mark.django_db
def test_a_reset_mails_no_link_to_an_unconfirmed_address(mail, django_capture_on_commit_callbacks):
    _reset("b12-r6-unconfirmed", django_capture_on_commit_callbacks, confirmed=False)

    assert _mailed_links(mail) == []


@pytest.mark.django_db
def test_two_resets_leave_exactly_one_working_link(mail, django_capture_on_commit_callbacks):
    _reset("b12-r6-twice", django_capture_on_commit_callbacks, times=2)

    first, second = _mailed_links(mail)
    answers = [APIClient().post(SIGN_IN, {"sign_in_token": raw}, format="json", HTTP_ORIGIN=ORIGIN)
               for raw in (first, second)]
    assert [answer.status_code for answer in answers] == [400, 200]


@pytest.mark.parametrize("error,refused", [
    (ConnectionRefusedError(), True), (socket.gaierror(), True), (smtplib.SMTPConnectError(421, b"no"), True),
    (TimeoutError(), False), (smtplib.SMTPServerDisconnected(), False), (ConnectionResetError(), False),
])
def test_only_a_server_never_reached_is_certainly_not_sent(error, refused):
    assert definite_nonacceptance(error) is refused


def test_a_server_never_reached_is_still_tried_again():
    log = SimpleNamespace(source_kind="", source_metadata={}, attempts=1)
    failed_delivery(log, ConnectionRefusedError())

    assert log.email_retryable is True


class _Rows:
    """A queryset whose every step returns itself and whose ``first`` answers ``value``."""

    def __init__(self, value):
        self.value = value

    def __getattr__(self, name):
        return lambda *args, **kwargs: self

    def first(self):
        return self.value


@pytest.mark.parametrize("hours,alert,carried", [(1, 5, True), (-1, 5, False), (1, 4, False)])
def test_only_the_resets_own_alert_carries_a_link_in_time(monkeypatch, hours, alert, carried):
    from apps.accounts.models import SecurityAlert

    link = SimpleNamespace(expires_at=timezone.now() + timedelta(hours=hours), created_at=timezone.now(),
                           context={"reset": True}, save=lambda **kwargs: None)
    monkeypatch.setattr(MFAChallenge, "objects", _Rows(link))
    monkeypatch.setattr(SecurityAlert, "objects", _Rows(alert))
    monkeypatch.setattr(security_sign_in_link, "_unchanged", lambda found, user: True)

    url = security_sign_in_link.link_for_reset.__wrapped__(object(), 5)

    assert (url is not None) is carried


@pytest.mark.django_db
@pytest.mark.parametrize("expired", [True, False])
def test_a_waiting_link_never_rides_a_later_alert(mail, django_capture_on_commit_callbacks, expired):
    capture = django_capture_on_commit_callbacks
    user = _reset(f"b12-r6-later-{int(expired)}", capture, confirmed=False)
    if expired:
        MFAChallenge.objects.filter(user=user, context__reset=True).update(expires_at=timezone.now())
    User.objects.filter(pk=user.pk).update(email_verified_at=timezone.now())

    with capture(execute=True):
        security_alerts.create(User.objects.get(pk=user.pk), "mfa_changed")

    assert mail and _mailed_links(mail) == []


@pytest.mark.parametrize("status,acceptance,never", [
    ("skipped", None, True), ("skipped", "unknown", False), ("failed", "definite_nonacceptance", True),
    ("pending", "definite_nonacceptance", True), ("failed", "unknown", False), ("sent", None, False),
])
def test_which_mails_certainly_never_left(status, acceptance, never):
    metadata = {"acceptance": acceptance} if acceptance else {}

    assert security_sign_in_link._never_left(status, metadata) is never


def test_a_later_refusal_does_not_undo_an_unanswered_try():
    assert security_sign_in_link.acceptance_after({"acceptance": "unknown"}, True) == "unknown"
    assert security_sign_in_link.acceptance_after({}, True) == "definite_nonacceptance"

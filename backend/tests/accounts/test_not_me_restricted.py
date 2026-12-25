"""PostgreSQL: a restricted or suspended person comes back after "This wasn't me"; a disabled one does not (361)."""

import pytest
from rest_framework.test import APIClient

from apps.accounts import security_alerts
from apps.accounts.models import PasswordResetEnvelope, User
from apps.accounts.services_password_reset_drain import drain_password_reset_envelopes
from tests.accounts.login_risk_helpers import ORIGIN, code_from, mail  # noqa: F401
from tests.accounts.test_email_change_2263 import _not_me, _token
from tests.accounts.test_email_change_undo_2307 import _undo_preview
from tests.payments.account_helpers import make_payer
from tests.payments.test_borrower_charge_visibility import _loan_deposit
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db
NEW_PASSWORD = "Back again to pay 361!"


@pytest.fixture
def codes(monkeypatch):
    sent = []
    drain = "apps.accounts.services_password_reset_drain."
    monkeypatch.setattr(drain + "email_enabled", lambda: True)
    monkeypatch.setattr(drain + "send_password_reset_otp", lambda to, code, **kw: sent.append((to, code)) or 1)
    monkeypatch.setattr("apps.accounts.views_password.email_enabled", lambda: True)
    return sent


def _alerted(name, sent, capture, **fields):
    from django.utils import timezone

    space = make_space(name)
    user = make_payer(f"{name}-member", space)
    User.objects.filter(pk=user.pk).update(email=f"{name}@example.test", email_verified_at=timezone.now(), **fields)
    user.refresh_from_db()
    with capture(execute=True):
        security_alerts.create(user, "new_device")
    return space, user, _token(sent, "security_login_new_device")


@pytest.mark.parametrize("state", ["restricted", "suspended"])
def test_the_code_is_queued_delivered_and_accepted_and_reaches_the_charges_only(
        mail, codes, django_capture_on_commit_callbacks, state):  # noqa: F811
    capture = django_capture_on_commit_callbacks
    space, user, token = _alerted(f"back-{state}", mail, capture, access_status=state)
    debt = _loan_deposit(space, user)
    assert _undo_preview(token)["password_reset_requested"] is True
    used = _not_me(token, capture)
    assert used.status_code == 200 and used.data["password_reset_requested"] is True, used.data
    drain_password_reset_envelopes(owner="worker")
    ((address, code),) = codes
    assert address == user.email
    browser = APIClient(HTTP_ORIGIN=ORIGIN)
    with capture(execute=True):
        done = browser.post("/api/v1/auth/reset-password", {
            "email": user.email, "code": code, "new_password": NEW_PASSWORD}, format="json")
        assert done.status_code == 200, done.data
    with capture(execute=True):
        first = browser.post("/api/v1/auth/login", {"username": user.username, "password": NEW_PASSWORD}, format="json")
    assert first.status_code == 200, first.data
    if "access" not in first.data:  # the devices were forgotten, so the sign-in asks for the mailed code
        first = browser.post("/api/v1/auth/mfa/verify", {
            "challenge": first.data["challenge"], "code": code_from(mail), "factor": "email_code"}, format="json")
        assert first.status_code == 200, first.data
    browser.credentials(HTTP_AUTHORIZATION=f"Bearer {first.data['access']}")
    listed = browser.get(f"/api/v1/member/makerspaces/{space.pk}/payments")
    assert listed.status_code == 200 and any(row["id"] == debt.pk for row in listed.data)
    assert browser.get("/api/v1/auth/me").status_code == 401


@pytest.mark.parametrize("password_on", [True, False])
def test_a_disabled_person_is_promised_nothing_and_gets_nothing(
        mail, codes, monkeypatch, django_capture_on_commit_callbacks, password_on):  # noqa: F811
    from apps.accounts import security_sign_in_link

    monkeypatch.setattr(security_sign_in_link, "needed", lambda user, found: not password_on)
    capture = django_capture_on_commit_callbacks
    _space, user, token = _alerted("back-disabled", mail, capture)
    User.objects.filter(pk=user.pk).update(is_active=False)
    mail.clear()
    planned, used = _undo_preview(token), _not_me(token, capture).data
    for answer in (planned, used):
        assert answer["password_reset_requested"] is False and not answer["sign_in_link"]
    drain_password_reset_envelopes(owner="worker")
    assert codes == [] and mail == [] and not PasswordResetEnvelope.objects.filter(user=user).exists()

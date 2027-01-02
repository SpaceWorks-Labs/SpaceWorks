"""A superadmin can check platform mail with one message to their own address (persona-fx-backup F6)."""
from types import SimpleNamespace

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User
from apps.admin_api import views_platform_email_test as subject


@pytest.fixture
def post(monkeypatch):
    state = SimpleNamespace(sent=[], on=True, accepted=True)
    monkeypatch.setattr(subject, "email_enabled", lambda: state.on)
    monkeypatch.setattr(subject.PlatformEmailTestView, "throttle_classes", [])

    def probe(*, actor, recipient):
        from django.core.validators import validate_email
        validate_email(recipient)  # the real helper's first line
        state.sent.append(recipient)
        return SimpleNamespace(accepted=state.accepted,
                               code="provider_accepted" if state.accepted else "email_probe_not_accepted")

    monkeypatch.setattr(subject, "probe_mail", probe)

    def call(allowed=True, email="root@example.org"):
        monkeypatch.setattr(subject.IsActiveSuperAdmin, "has_permission", lambda *_args: allowed)
        request = APIRequestFactory().post(
            "/api/v1/admin/platform/email-settings/test", {"recipient": "x@evil.test"}, format="json")
        force_authenticate(request, user=User(pk=1, username="root", email=email))
        return subject.PlatformEmailTestView.as_view()(request)

    state.call = call
    return state


def test_the_test_goes_only_to_the_superadmins_own_address(post):
    answer = post.call()
    assert answer.status_code == 200 and answer.data == {"accepted": True, "code": "provider_accepted"}
    assert post.sent == ["root@example.org"]


def test_everybody_else_is_refused_and_nothing_is_sent(post):
    assert post.call(allowed=False).status_code == 403 and post.sent == []


@pytest.mark.parametrize("on, accepted, email, code", [
    (False, True, "root@example.org", "email_not_configured"),
    (True, False, "root@example.org", "email_probe_not_accepted"),
    (True, True, "", "no_account_email"),
])
def test_a_refused_test_says_why(post, on, accepted, email, code):
    post.on, post.accepted = on, accepted
    answer = post.call(email=email)
    assert answer.status_code == 422 and answer.data == {"accepted": False, "code": code}

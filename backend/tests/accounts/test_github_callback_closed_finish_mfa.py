"""MEMBER-FINISH-A (decisions 1208, 1220): the GitHub browser callback in its closed state.

The GitHub provider is stubbed exactly as in `test_github_auth` (no network). A linked GitHub identity whose account
is switched off or has asked for deletion is refused exactly 403 `access_denied` and no session is issued; the
attempt is still burned, so the same state cannot be replayed. The live control is the same identity on an active account.
"""
from django.utils import timezone

import pytest
from apps.accounts.models import OidcBrowserAttempt, User
from apps.accounts.models_social import SocialIdentity
from tests.accounts.test_github_auth import (  # noqa: F401  (fixtures are imported so pytest registers them here)
    account, callback, configured, github, link, start,
)

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("change", [
    {"is_active": False},
    {"deletion_requested_at": timezone.now()},
])
def test_a_linked_identity_on_a_closed_account_is_403_access_denied_with_no_session(github, change):
    user = account()
    link(user)
    User.objects.filter(pk=user.pk).update(**change)
    result = callback(start())
    assert (result.status_code, result.data["code"]) == (403, "access_denied")
    assert "refresh_token" not in result.cookies and "access" not in result.data
    assert OidcBrowserAttempt.objects.get().consumed_at is not None
    assert SocialIdentity.objects.filter(user=user).count() == 1


def test_the_same_identity_on_an_active_account_signs_in_and_a_spent_attempt_is_401_social_invalid(github):
    user = account()
    link(user)
    started = start()
    live = callback(started)
    assert (live.status_code, live.data["outcome"]) == (200, "existing")
    replay = callback(started)
    assert (replay.status_code, replay.data["code"]) == (401, "social_invalid")

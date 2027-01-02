"""aud-security P2-F10: changing a password in /control/ revokes, audits and alerts like the API route."""

import pytest
from django.core.cache import cache
from django.urls import reverse
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from apps.accounts.models import SecurityAlert
from apps.audit.models import AuditLog
from tests.accounts.reauth_helpers import force_recent_control_login, session_token
from tests.accounts.ua1_helpers import platform

pytestmark = pytest.mark.django_db
HOST = {"HTTP_HOST": "localhost", "REMOTE_ADDR": "127.0.0.1"}


def _form(old, new):
    return {"old_password": old, "new_password1": new, "new_password2": new}


def test_the_change_revokes_audits_alerts_and_keeps_this_session(client):
    cache.clear()
    root = platform("control-password-root")
    root.set_password("Old control phrase 71!")
    root.save(update_fields=["password"])
    force_recent_control_login(client, root)
    sid = session_token(root)["sid"]
    generation = root.credential_generation
    url = reverse("admin:password_change")
    response = client.post(url, _form("Old control phrase 71!", "New control phrase 93!"), **HOST)
    assert response.status_code == 302, response.content[:400]
    root.refresh_from_db()
    assert root.check_password("New control phrase 93!") and root.credential_generation == generation + 1
    assert OutstandingToken.objects.get(jti=sid).blacklistedtoken is not None
    row = AuditLog.objects.get(action="user.password_changed", target_id=str(root.pk))
    assert row.meta == {"via": "control"}
    assert SecurityAlert.objects.filter(user=root, kind="password_changed").count() == 1
    assert client.get(reverse("admin:index"), **HOST).status_code == 200


def test_wrong_current_passwords_run_out(client):
    cache.clear()
    root = platform("control-password-guesses")
    force_recent_control_login(client, root)
    url = reverse("admin:password_change")
    for _ in range(20):
        assert client.post(url, _form("wrong", "New control phrase 93!"), **HOST).status_code == 200
    assert client.post(url, _form("wrong", "New control phrase 93!"), **HOST).status_code == 429
    assert not AuditLog.objects.filter(action="user.password_changed").exists()

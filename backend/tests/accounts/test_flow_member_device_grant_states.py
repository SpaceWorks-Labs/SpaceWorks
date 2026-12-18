"""FLOW-MEMBER (decision 1139): device grants edited in every state, and the event-role step-up.

`DELETE auth/device/grants/<id>` revokes one of the caller's own devices; `POST auth/device/event-grant` steps a
device session up to one event. Both answer a foreign or unknown target with the same refusal as a missing one.
"""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.mfa_crypto import totp
from apps.accounts.models import DeviceGrant
from apps.accounts.models_mfa import UserMFA
from apps.accounts.services_device_tokens import issue_device_token_pair
from apps.audit.models import AuditLog
from apps.events.models import EventStaffGrant
from tests.accounts.account_factories import device_grant
from tests.accounts.mfa_helpers import enrolled
from tests.accounts.test_device_staff_grants import APP, attestation
from tests.events.staff_grant_helpers import grant_fixture
from tests.return_helpers import make_user

pytestmark = pytest.mark.django_db
PASSWORD = "staff-grant-password-123"
EVENT_GRANT = "/api/v1/auth/device/event-grant"
LOGIN = "/api/v1/auth/device/login"
VERIFY = "/api/v1/auth/mfa/verify"


def _bearer(access):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return client


def _url(grant):
    return f"/api/v1/auth/device/grants/{grant.pk}"


def _two_devices(username):
    user = make_user(username, password="strong-device-password")
    keep, other = device_grant(user), device_grant(user, platform="apple", app_id="org.spaceworks.app")
    return user, keep, other, _bearer(issue_device_token_pair(user, keep)[0]), _bearer(issue_device_token_pair(user, other)[0])


def test_revoking_an_active_device_is_audited_and_ends_only_that_session():
    user, keep, other, keep_client, other_client = _two_devices("fmem-grant-active")
    assert keep_client.delete(_url(other)).status_code == 204
    other.refresh_from_db()
    assert other.status == "revoked" and other.revoked_at is not None
    assert AuditLog.objects.filter(action="auth.device_grant_revoked", actor=user).count() == 1
    assert other_client.get("/api/v1/auth/me").status_code == 401
    assert keep_client.get("/api/v1/auth/me").status_code == 200


def test_revoking_an_already_revoked_device_is_204_and_keeps_the_first_revocation_stamp():
    _user, _keep, other, keep_client, _other_client = _two_devices("fmem-grant-twice")
    assert keep_client.delete(_url(other)).status_code == 204
    other.refresh_from_db()
    first = other.revoked_at
    assert keep_client.delete(_url(other)).status_code == 204
    other.refresh_from_db()
    assert other.status == "revoked" and other.revoked_at == first  # the evidence of when it ended is not rewritten
    assert AuditLog.objects.filter(action="auth.device_grant_revoked").count() == 1


def test_a_foreign_grant_id_is_404_and_changes_nothing_and_anonymous_is_401():
    _user, _keep, _other, keep_client, _oc = _two_devices("fmem-grant-mine")
    stranger = make_user("fmem-grant-stranger", password="strong-device-password")
    theirs = device_grant(stranger)
    assert keep_client.delete(_url(theirs)).status_code == 404
    theirs.refresh_from_db()
    assert theirs.status == "active"
    assert APIClient().delete(_url(theirs)).status_code == 401


def _mobile_on(space):
    space.enabled_modules = sorted({*space.enabled_modules, "mobile"})  # device login is a deployment-level module
    space.save(update_fields=["enabled_modules"])


def _member_login(user, settings, monkeypatch):
    client = APIClient()
    payload = {**APP, "username": user.username, "password": PASSWORD, **attestation(client, settings, monkeypatch)}
    first = client.post(LOGIN, payload, format="json")
    assert first.status_code == 200, first.data
    return first


def _verify(first, secret):
    return APIClient().post(VERIFY, {"challenge": first.data["challenge"],
                                     "code": totp(secret, int(timezone.now().timestamp() // 30))}, format="json")


def _event_step(user, event, settings, monkeypatch):
    _row, secret = enrolled(user)
    done = _verify(_member_login(user, settings, monkeypatch), secret)
    assert done.status_code == 200, done.data
    UserMFA.objects.filter(user=user).update(last_step=-1)
    step = _bearer(done.data["access"]).post(
        EVENT_GRANT, {"event_id": event.pk, **attestation(APIClient(), settings, monkeypatch)}, format="json")
    return step, secret


def test_active_event_role_steps_up_to_an_event_grant_limited_to_that_event(settings, monkeypatch):
    space, _manager, user, event, _grant = grant_fixture(slug="fmem-event-step", grantee="fmem-event-judge")
    _mobile_on(space)
    step, secret = _event_step(user, event, settings, monkeypatch)
    assert step.status_code == 200 and step.data["mfa_required"], step.data
    UserMFA.objects.filter(user=user).update(last_step=-1)
    done = _verify(step, secret)
    assert done.status_code == 200, done.data
    grant = DeviceGrant.objects.get(user=user, authority="event")
    assert grant.event_id == event.pk and grant.staff_makerspace_id is None
    assert AuditLog.objects.filter(action="auth.event_grant_issued", actor=user).exists()


def test_lost_event_role_and_unknown_event_get_the_same_403_and_issue_nothing(settings, monkeypatch):
    space, _manager, user, event, grant = grant_fixture(slug="fmem-event-lost", grantee="fmem-event-lost-user")
    _mobile_on(space)
    EventStaffGrant.objects.filter(pk=grant.pk).update(revoked_at=timezone.now())  # the role ended
    step, _secret = _event_step(user, event, settings, monkeypatch)
    assert step.status_code == 403 and str(step.data["code"]) == "event_role_required"
    again = _bearer(_member_access(user, settings, monkeypatch)).post(
        EVENT_GRANT, {"event_id": 987654321, **attestation(APIClient(), settings, monkeypatch)}, format="json")
    assert again.status_code == 403 and str(again.data["code"]) == "event_role_required"
    assert again.data["detail"] == step.data["detail"]  # an unknown event is indistinguishable from a lost role
    assert not DeviceGrant.objects.filter(user=user, authority="event").exists()


def _member_access(user, settings, monkeypatch):
    _row, secret = enrolled(user)
    UserMFA.objects.filter(user=user).update(last_step=-1)
    return _verify(_member_login(user, settings, monkeypatch), secret).data["access"]


def test_event_grant_is_401_for_anonymous():
    assert APIClient().post(EVENT_GRANT, {"event_id": 1}, format="json").status_code == 401

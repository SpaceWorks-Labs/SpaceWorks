"""FLOW-MEMBER (decision 1139): forgetting a remembered device and revoking an account session, in each state.

A forgotten device and an already revoked session are not revoked twice (the first stamp is evidence); a foreign id
is the same 404 as a missing one; an anonymous caller is 401.
"""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import DeviceGrant, KnownDevice
from apps.accounts.services_device_tokens import issue_device_token_pair
from apps.audit.models import AuditLog
from tests.accounts.account_factories import device_grant
from tests.events.checkin_helpers import make_member
from tests.return_helpers import authenticated_client, make_space, make_user

pytestmark = pytest.mark.django_db


def _known(user, label="Firefox on Windows", salt="a"):
    return KnownDevice.objects.create(user=user, device_hmac=salt * 64, ua_label=label, last_verified_at=timezone.now())


def test_forgetting_a_remembered_device_is_204_once_then_404_and_keeps_the_first_stamp():
    user = make_user("fm-known-me", password="x-Strong-pass-12")
    row = _known(user)
    client = authenticated_client(user)
    url = f"/api/v1/auth/devices/{row.pk}"
    assert client.delete(url).status_code == 204
    first = KnownDevice.objects.get(pk=row.pk).revoked_at
    assert first is not None
    assert client.delete(url).status_code == 404
    assert KnownDevice.objects.get(pk=row.pk).revoked_at == first
    assert AuditLog.objects.filter(action="auth.device_forgotten", actor=user).count() == 1


def test_forgetting_a_foreign_device_is_404_and_anonymous_is_401_and_nothing_changes():
    me = make_user("fm-known-mine", password="x-Strong-pass-12")
    other = make_user("fm-known-other", password="x-Strong-pass-12")
    theirs = _known(other, salt="b")
    assert authenticated_client(me).delete(f"/api/v1/auth/devices/{theirs.pk}").status_code == 404
    assert APIClient().delete(f"/api/v1/auth/devices/{theirs.pk}").status_code == 401
    assert KnownDevice.objects.get(pk=theirs.pk).revoked_at is None


def _session_world(slug):
    space = make_space(slug)
    user = make_member(space, username=f"{slug}-me")
    space.enabled_features = sorted({*space.enabled_features, "membership.self_service"})
    space.save(update_fields=["enabled_features"])
    keep, other = device_grant(user), device_grant(user, platform="apple", app_id="org.spaceworks.app")
    return space, user, other, authenticated_client(user)


def _url(space, session_id):
    return f"/api/v1/member/makerspaces/{space.pk}/account/sessions/{session_id}"


def test_revoking_a_device_session_twice_keeps_the_first_revocation_stamp():
    space, user, other, client = _session_world("fm-session-twice")
    assert client.delete(_url(space, f"device:{other.pk}")).status_code == 204
    first = DeviceGrant.objects.get(pk=other.pk)
    assert first.status == "revoked" and first.revoked_at is not None
    stamp = first.revoked_at
    assert client.delete(_url(space, f"device:{other.pk}")).status_code == 204
    assert DeviceGrant.objects.get(pk=other.pk).revoked_at == stamp


def test_unknown_malformed_and_foreign_session_ids_are_404_and_change_nothing():
    space, user, other, client = _session_world("fm-session-ids")
    stranger = make_user("fm-session-stranger", password="x-Strong-pass-12")
    theirs = device_grant(stranger)
    for sid in ("nocolon", "device:not-a-uuid", f"device:{theirs.pk}", "mystery:1"):
        response = client.delete(_url(space, sid))
        assert response.status_code == 404, sid
    assert DeviceGrant.objects.get(pk=theirs.pk).status == "active"


def test_session_revoke_is_404_when_the_switch_is_off_or_not_a_member_and_401_anonymous():
    space, user, other, client = _session_world("fm-session-gates")
    space.enabled_features = sorted(set(space.enabled_features) - {"membership.self_service"})
    space.save(update_fields=["enabled_features"])
    off = client.delete(_url(space, f"device:{other.pk}"))
    assert off.status_code == 404 and str(off.data["code"]) == "feature_disabled"
    outsider = authenticated_client(make_user("fm-session-outsider", password="x-Strong-pass-12"))
    assert outsider.delete(_url(space, f"device:{other.pk}")).status_code == 404
    assert APIClient().delete(_url(space, f"device:{other.pk}")).status_code == 401
    assert DeviceGrant.objects.get(pk=other.pk).status == "active"

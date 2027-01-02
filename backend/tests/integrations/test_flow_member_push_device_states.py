"""FLOW-MEMBER (decision 1139): native push devices registered, re-registered and removed in each state.

A token is owned by one account per space; re-registering revives an inactive row; removing an inactive row is a
no-op that keeps the first invalidation stamp and audit entry; a foreign id or another space is the same 404.
"""
import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.integrations.models import PushDevice
from tests.return_helpers import make_space
from tests.test_native_push import device_client, push_member

pytestmark = pytest.mark.django_db
URL = "/api/v1/integrations/push/devices"
BODY = {"token": "d" * 64, "provider": "apns", "environment": "development"}


@pytest.fixture(autouse=True)
def key(settings):
    settings.PUSH_TOKEN_HMAC_KEY = "h" * 64


def _world(slug):
    space = make_space(slug)
    me = push_member(f"{slug}-me", space)
    client, _grant = device_client(me, space)
    return space, me, client


def test_register_is_201_then_200_for_the_same_token_and_revives_an_inactive_device():
    space, me, client = _world("fm-push-reg")
    first = client.post(URL, BODY, format="json")
    assert first.status_code == 201
    again = client.post(URL, BODY, format="json")
    assert again.status_code == 200 and again.data["id"] == first.data["id"]
    assert PushDevice.objects.count() == 1
    assert client.delete(f"{URL}/{first.data['id']}").status_code == 204
    revived = client.post(URL, BODY, format="json")
    assert revived.status_code == 200 and revived.data["id"] == first.data["id"]
    device = PushDevice.objects.get()
    assert device.active is True and device.invalidated_at is None


def test_a_token_owned_by_another_account_is_409_and_the_owner_keeps_it():
    space, me, client = _world("fm-push-owner")
    assert client.post(URL, BODY, format="json").status_code == 201
    other = push_member("fm-push-owner-other", space)
    other_client, _ = device_client(other, space)
    refused = other_client.post(URL, BODY, format="json")
    assert refused.status_code == 409 and str(refused.data["code"]) == "push_token_ownership_conflict"
    assert PushDevice.objects.get().user_id == me.pk


def test_identity_that_does_not_match_the_attested_device_is_403_and_stores_nothing():
    _space, _me, client = _world("fm-push-identity")
    refused = client.post(URL, {**BODY, "provider": "fcm"}, format="json")
    assert refused.status_code == 403 and str(refused.data["code"]) == "push_identity_mismatch"
    assert not PushDevice.objects.exists()


def test_removing_an_inactive_device_is_204_and_keeps_the_first_stamp_and_audit_entry():
    space, me, client = _world("fm-push-twice")
    pk = client.post(URL, BODY, format="json").data["id"]
    assert client.delete(f"{URL}/{pk}").status_code == 204
    first = PushDevice.objects.get(pk=pk).invalidated_at
    assert first is not None
    assert client.delete(f"{URL}/{pk}").status_code == 204
    assert PushDevice.objects.get(pk=pk).invalidated_at == first
    assert AuditLog.objects.filter(action="push.device_deleted", makerspace=space).count() == 1


def test_foreign_device_other_space_and_anonymous_are_refused_and_change_nothing():
    space, me, client = _world("fm-push-tenancy")
    pk = client.post(URL, BODY, format="json").data["id"]
    other = push_member("fm-push-tenancy-other", space)
    other_client, _ = device_client(other, space)
    assert other_client.delete(f"{URL}/{pk}").status_code == 404
    elsewhere = make_space("fm-push-tenancy-elsewhere")
    stranger = push_member("fm-push-tenancy-stranger", elsewhere)
    stranger_client, _ = device_client(stranger, elsewhere)
    assert stranger_client.delete(f"{URL}/{pk}").status_code == 404
    assert APIClient().delete(f"{URL}/{pk}").status_code == 401
    assert APIClient().post(URL, BODY, format="json").status_code == 401
    assert PushDevice.objects.get(pk=pk).active is True


def test_a_token_left_by_an_unregistered_account_moves_to_the_next_one_and_cancels_queued_work():
    from apps.integrations.models_tracking import PushDeliveryAttempt
    from apps.integrations.models import NotificationDeliveryLog

    space, me, client = _world("fm-push-handover")
    old_id = client.post(URL, BODY, format="json").data["id"]
    old = PushDevice.objects.get(pk=old_id)
    log = NotificationDeliveryLog.objects.create(
        makerspace=space, channel="native_push", feature="printing", event="submitted", text_body="queued for me")
    attempt = PushDeliveryAttempt.objects.create(delivery_log=log, push_device=old, recipient=me, status="failed")
    assert client.delete(f"{URL}/{old_id}").status_code == 204
    other = push_member("fm-push-handover-other", space)
    other_client, _ = device_client(other, space)
    taken = other_client.post(URL, BODY, format="json")
    assert taken.status_code == 201 and taken.data["id"] != old_id
    old.refresh_from_db()
    attempt.refresh_from_db()
    assert old.user_id == me.pk and not old.active and old.token_ciphertext == ""
    assert attempt.status == "skipped" and attempt.last_error == "device_reassigned"
    new = PushDevice.objects.get(pk=taken.data["id"])
    assert new.user_id == other.pk and new.active and new.get_token() == BODY["token"]
    audit = AuditLog.objects.filter(action="push.device_registered", makerspace=space).order_by("-pk").first()
    assert audit.meta["replaced_device_id"] == old_id


def test_a_lapsed_session_does_not_hold_the_phone_and_a_later_sign_in_still_does():
    from datetime import timedelta

    from django.utils import timezone

    from apps.accounts.models_devices import DeviceRefreshToken

    space, me, client = _world("fm-push-lapsed")
    old_id = client.post(URL, BODY, format="json").data["id"]
    other = push_member("fm-push-lapsed-other", space)
    other_client, _ = device_client(other, space)
    mine = DeviceRefreshToken.objects.filter(family__user=me)
    mine.update(expires_at=timezone.now() - timedelta(seconds=1))
    device_client(me, space)  # signed in again on the same install, push not yet re-registered
    assert other_client.post(URL, BODY, format="json").status_code == 409
    mine.update(expires_at=timezone.now() - timedelta(seconds=1))
    taken = other_client.post(URL, BODY, format="json")
    assert taken.status_code == 201
    old = PushDevice.objects.get(pk=old_id)
    assert not old.active and old.token_ciphertext == ""

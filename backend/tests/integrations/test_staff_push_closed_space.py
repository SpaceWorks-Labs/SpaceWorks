"""Staff push in a space that closes: a closed one claims and sends nothing, and a message that left is no failure."""
from types import SimpleNamespace

import pytest

from apps.integrations import push
from apps.integrations.models import NotificationDeliveryLog, PushDevice
from apps.integrations.models_tracking import PushDeliveryAttempt
from apps.notifications.push_space import REFUSED
from tests.accounts.account_factories import device_grant
from tests.closed_space_helpers import CLOSED, close
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db


@pytest.fixture
def staff(monkeypatch):
    space = make_space("push-closed")
    user = make_member("push-closed-staff", space)
    PushDevice.objects.create(user=user, makerspace=space, device_grant=device_grant(user, platform="android"), provider="fcm",
                              environment="development", token_fingerprint="a", token_ciphertext="unused")
    log = NotificationDeliveryLog.objects.create(
        makerspace=space, channel="native_push", feature="hardware_requests", event="submitted")
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda *a: True)
    monkeypatch.setattr(push.PlatformPushSettings, "load", lambda: SimpleNamespace(fcm_configured=True, apns_configured=False))
    monkeypatch.setattr(push, "staff_user_ids_for_feature", lambda *a, **k: [user.pk])
    monkeypatch.setattr("apps.notifications.preferences.personal_enabled", lambda *a, **k: True)
    return SimpleNamespace(space=space, log=log)


@pytest.mark.parametrize("how", CLOSED)
def test_staff_push_claims_and_sends_nothing_in_a_closed_space(staff, monkeypatch, how):
    monkeypatch.setattr(push, "send_device_push", lambda *a, **k: pytest.fail("sent"))
    close(staff.space, how)
    with pytest.raises(REFUSED):
        push.deliver_native_push(staff.log)
    assert not PushDeliveryAttempt.objects.exists()


@pytest.mark.parametrize("how", CLOSED)
def test_staff_push_that_left_while_the_space_closed_is_no_failure(staff, monkeypatch, how):
    monkeypatch.setattr(push, "send_device_push", lambda *a, **k: close(staff.space, how) or True)
    assert push.deliver_native_push(staff.log) is True  # a failure here would send it again
    attempt = PushDeliveryAttempt.objects.get()
    assert (attempt.status, attempt.attempts) == ("sending", 1)

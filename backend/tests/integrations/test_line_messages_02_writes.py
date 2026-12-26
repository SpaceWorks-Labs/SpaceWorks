from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspace
from apps.integrations import timing_settings, views_platform_chat_templates, views_push, webhooks
from apps.integrations.models_chat_templates import ChatTemplate
from apps.integrations.models_push import PushDevice
from apps.integrations.models_timing import NotificationTimingPolicy
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.r2_parity_followups_local.test_space_chat_templates import BODY, url as template_url
from tests.r2_superadmin_local.helpers import api as chat_client
from tests.return_helpers import authenticated_client, make_member, make_space
from tests.test_native_push import device_client, push_member


def test_webhook_does_not_repost_after_response_timeout(monkeypatch):
    first, second = Mock(), Mock()
    first.getresponse.side_effect = TimeoutError
    second.getresponse.return_value = SimpleNamespace(status=200, getheader=Mock(return_value=None))
    connections = Mock(side_effect=[first, second])
    monkeypatch.setattr(webhooks, "_PinnedHTTPSConnection", connections)
    target = SimpleNamespace(url="https://example.test/events", addresses=("first", "second"),
                             request_target="/events", host_header="example.test")

    with pytest.raises(TimeoutError):
        webhooks._post_to_target(target, b"{}")

    first.connect.assert_called_once()
    first.request.assert_called_once()
    second.request.assert_not_called()
    first.close.assert_called_once()


def test_webhook_can_fail_over_before_any_post(monkeypatch):
    first, second = Mock(), Mock()
    first.connect.side_effect = TimeoutError
    second.getresponse.return_value = SimpleNamespace(status=200, getheader=Mock(return_value=None))
    monkeypatch.setattr(webhooks, "_PinnedHTTPSConnection", Mock(side_effect=[first, second]))
    target = SimpleNamespace(url="https://example.test/events", addresses=("first", "second"),
                             request_target="/events", host_header="example.test")

    assert webhooks._post_to_target(target, b"{}") == (200, None)
    first.request.assert_not_called()
    first.close.assert_called_once()
    second.request.assert_called_once()


@pytest.fixture
def native(settings):
    settings.PUSH_TOKEN_HMAC_KEY = "h" * 64
    space = make_space("line-native-push")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"member_accounts", "mobile"})
    space.enabled_features = sorted(set(space.enabled_features) | {"mobile.push"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    user = push_member("line-native-member", space)
    client, grant = device_client(user, space)
    return space, user, client, grant


@pytest.mark.django_db
def test_push_registration_logs_only_the_exception_type(native, settings, caplog):
    _, _, client, _ = native
    settings.PUSH_TOKEN_HMAC_KEY = ""
    token = "a" * 64
    response = client.post(reverse("push-device-list-create"),
                           {"provider": "apns", "environment": "development", "token": token}, format="json")

    assert response.status_code == 503
    assert response.json()["code"] == "push_unavailable"
    event, = [record for record in caplog.records if record.message == "push_registration_failed"]
    assert event.error_class == "RuntimeError"
    assert token not in caplog.text
    assert not PushDevice.objects.exists()


@pytest.mark.django_db
def test_unregister_rechecks_after_waiting_for_space_lock(native, monkeypatch):
    space, user, client, grant = native
    device = PushDevice(makerspace=space, user=user, device_grant=grant, provider="apns",
                        environment="development", token_fingerprint="1" * 64)
    device.set_token("test-token")
    device.save()
    invalidated_at = timezone.now()
    lock = views_push.lock_notification_makerspaces

    def first_delete_wins(*args, **kwargs):
        lock(*args, **kwargs)
        PushDevice.objects.select_for_update().get(pk=device.pk)  # the other delete holds the row as this one does
        PushDevice.objects.filter(pk=device.pk).update(active=False, invalidated_at=invalidated_at)
        audit.record(user, "push.device_deleted", makerspace=space, target=device)

    monkeypatch.setattr(views_push, "lock_notification_makerspaces", first_delete_wins)
    response = client.delete(reverse("push-device-detail", kwargs={"device_id": device.pk}))

    assert response.status_code == 204
    device.refresh_from_db()
    assert (device.active, device.invalidated_at) == (False, invalidated_at)
    assert AuditLog.objects.filter(makerspace=space, action="push.device_deleted").count() == 1


@pytest.mark.django_db
def test_telegram_test_alert_conceals_existing_module_off_space():
    space = make_space("line-telegram-member")
    space.enabled_modules = [key for key in space.enabled_modules if key != "telegram"]
    space.save(update_fields=["enabled_modules"])
    member = make_member("line-telegram-person", space, membership_role="member", role=User.Role.REQUESTER)
    client = authenticated_client(member)
    url = reverse("telegram-test-alert")

    actual = client.post(url, {"makerspace_id": space.pk, "message": "Test"}, format="json")
    missing = client.post(url, {"makerspace_id": 999999999, "message": "Test"}, format="json")

    assert (actual.status_code, actual.json()) == (missing.status_code, missing.json())
    assert (actual.status_code, actual.json()["code"]) == (404, "not_found")


@pytest.mark.django_db
def test_reimbursement_timing_rechecks_module_after_taking_space_lock(monkeypatch):
    space = live_space("line-timing-lock", MODULE_KEYS)
    actor = make_staff(space, username="line-timing-actor")
    real_lock = timing_settings.require_module_locked

    def lock_after_uninstall(*args):
        lock_makerspace(space.pk, role="write", no_key=True)  # an uninstall writes under the space lock
        type(space).objects.filter(pk=space.pk).update(
            enabled_modules=[key for key in space.enabled_modules if key != "event_reimbursements"],
        )
        return real_lock(*args)

    monkeypatch.setattr(timing_settings, "require_module_locked", lock_after_uninstall)
    url = reverse("notification-timing-policy", kwargs={"makerspace_id": space.pk})
    response = authenticated_client(actor).patch(
        url, {"event_options": {"reimbursement.queue": {"digest": True}}}, format="json",
    )

    assert (response.status_code, response.json()["code"]) == (404, "module_disabled")
    assert response.json()["module"] == "event_reimbursements"
    assert not NotificationTimingPolicy.objects.filter(makerspace=space).exists()


@pytest.mark.django_db
def test_chat_create_checks_duplicates_after_acquiring_lock(monkeypatch):
    space = make_space("line-chat-create")
    actor = make_staff(space, username="line-chat-create-actor")
    lock = views_platform_chat_templates.lock_makerspaces

    def lock_after_other_create(*args, **kwargs):
        lock(*args, **kwargs)
        ChatTemplate.objects.create(makerspace=space, **BODY)

    monkeypatch.setattr(views_platform_chat_templates, "lock_makerspaces", lock_after_other_create)
    response = chat_client(actor).post(template_url(space), BODY, format="json")

    assert response.status_code == 400
    assert response.data["event"][0].code == "invalid"


@pytest.mark.django_db
def test_chat_patch_merges_with_row_read_under_lock(monkeypatch):
    space = make_space("line-chat-patch")
    actor = make_staff(space, username="line-chat-patch-actor")
    row = ChatTemplate.objects.create(makerspace=space, **BODY)
    lock = views_platform_chat_templates.lock_makerspaces

    def lock_after_other_patch(*args, **kwargs):
        lock(*args, **kwargs)
        ChatTemplate.objects.filter(pk=row.pk).update(text_body="Updated concurrently")

    monkeypatch.setattr(views_platform_chat_templates, "lock_makerspaces", lock_after_other_patch)
    response = chat_client(actor).patch(template_url(space, row.pk), {"is_active": False}, format="json")

    assert response.status_code == 200
    row.refresh_from_db()
    assert (row.is_active, row.text_body) == (False, "Updated concurrently")

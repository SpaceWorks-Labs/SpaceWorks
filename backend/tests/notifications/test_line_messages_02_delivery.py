from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models_destinations import NotificationDestination
from apps.integrations.models_push import PlatformPushSettings, PushDevice
from apps.integrations.push_fcm import PushProviderError
from apps.notifications import browser_firebase_challenge as proof
from apps.notifications import browser_firebase_delivery as firebase
from apps.notifications import escalation, views_browser_firebase
from apps.notifications.browser_alerts import allowed_endpoint
from apps.notifications.member_push import send_envelope_push
from apps.notifications.models_browser_alerts import BrowserAlertSubscription, NotificationEscalation
from apps.notifications.models_browser_firebase import BrowserFirebaseInstallation, BrowserFirebaseRegistration
from apps.notifications.models_inbox import NotificationInboxRow
from apps.notifications.models_push import MemberPushDelivery
from apps.operations.cloud_jobs.contracts import BudgetExpired
from tests.l2_local.test_inbox_escalation_health import inbox_row, on, space_with_staff
from tests.notifications.test_support_m1b import push_case  # noqa: F401
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db
FEATURE = "notifications.web_push"
PROJECT = "line-messages"
FID = "test-firebase-fid"


def test_escalation_ignores_processed_rows_before_taking_a_page():
    space, actor = space_with_staff("line-escalation-page")
    on(space, escalation.FEATURE)
    now = timezone.now()
    older_rows = [inbox_row(space, actor) for _ in range(50)]
    NotificationInboxRow.objects.filter(pk__in=[row.pk for row in older_rows]).update(
        created_at=now - timedelta(minutes=45),
    )
    NotificationEscalation.objects.bulk_create([
        NotificationEscalation(makerspace=space, event_key=row.event_key, feature=row.feature, event=row.event)
        for row in older_rows
    ])
    next_row = inbox_row(space, actor)
    NotificationInboxRow.objects.filter(pk=next_row.pk).update(created_at=now - timedelta(minutes=35))

    assert escalation.escalate_unseen_task() == {"escalated": 1, "failed": 0, "skipped": 0}
    assert NotificationEscalation.objects.filter(makerspace=space, event_key=next_row.event_key).exists()


def test_budget_stop_audits_incomplete_escalation_without_reposting(monkeypatch):
    space, actor = space_with_staff("line-escalation-budget")
    on(space, escalation.FEATURE)
    NotificationDestination.objects.create(makerspace=space, channel="telegram", label="Room", telegram_chat_id="-1")
    row = inbox_row(space, actor)
    NotificationInboxRow.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(minutes=45))
    provider = Mock(side_effect=BudgetExpired)
    monkeypatch.setattr("apps.integrations.dispatch_destination.deliver_text_to_destination", provider)

    assert escalation.escalate_unseen_task() == {"escalated": 0, "failed": 1, "skipped": 0}
    entry = AuditLog.objects.get(makerspace=space, action="notification.escalated")
    assert (entry.meta["aborted"], entry.meta["rooms"], entry.meta["attempted"]) == ("BudgetExpired", 0, 1)
    assert escalation.escalate_unseen_task() == {"escalated": 0, "failed": 0, "skipped": 0}
    provider.assert_called_once()


def test_browser_push_port_validation_returns_exact_field_error(monkeypatch):
    space, actor = space_with_staff("line-browser-port")
    on(space, FEATURE)
    monkeypatch.setattr("apps.notifications.views_browser_alerts.configured", lambda: True)
    endpoint = "https://fcm.googleapis.com:99999/test"
    assert allowed_endpoint(endpoint) is False
    url = reverse("notifications:browser-alert-subscriptions", kwargs={"makerspace_id": space.pk})
    response = authenticated_client(actor).post(
        url, {"endpoint": endpoint, "keys": {"p256dh": "a" * 80, "auth": "a" * 16}}, format="json",
    )

    assert response.status_code == 400
    assert response.data["endpoint"].code == "invalid"
    assert not BrowserAlertSubscription.objects.filter(makerspace=space, user=actor).exists()


def test_failed_firebase_send_releases_challenge_and_retry_slot(monkeypatch):
    cache.clear()
    actor, space = SimpleNamespace(pk=91), SimpleNamespace(pk=81)
    send = Mock(side_effect=[PushProviderError("unavailable"), None])
    monkeypatch.setattr(proof, "send_challenge", send)
    challenge = str(uuid4())
    values = {"actor": actor, "space": space, "project": PROJECT, "fid": FID,
              "challenge": challenge, "push_settings": None}

    with pytest.raises(PushProviderError):
        proof.begin(**values)
    assert cache.get(proof._key("proof", challenge)) is None
    assert proof.begin(**values) == {"challenge": challenge}
    assert send.call_count == 2


def test_firebase_revokes_registration_with_no_remaining_tenant_tie(monkeypatch):
    space, _ = space_with_staff("line-browser-orphan")
    outsider = make_user("line-browser-former-member")
    on(space, FEATURE)
    PlatformPushSettings.objects.create(pk=1, fcm_service_account="configured")
    identity = proof._mac("fid", PROJECT, FID)
    BrowserFirebaseInstallation.objects.create(user=outsider, fid_hmac=identity)
    row = BrowserFirebaseRegistration.objects.create(
        makerspace=space, user=outsider, project_id=PROJECT, fid_hmac=identity,
        fid_ciphertext="sealed", active=True, wake_pending_seq=1,
    )
    monkeypatch.setattr(firebase, "effective", lambda *_: {"configured": True, "config": {"project_id": PROJECT}})
    sent = Mock()
    monkeypatch.setattr(firebase, "send_inbox_hint", sent)

    assert firebase._deliver(row.pk) is False
    row.refresh_from_db()
    assert not row.active and row.revoked_at is not None
    assert not firebase._pending().filter(pk=row.pk).exists()
    sent.assert_not_called()


def test_firebase_unsubscribe_has_separate_budget_from_enrollment(monkeypatch):
    cache.clear()
    space, actor = space_with_staff("line-browser-throttles")
    on(space, FEATURE)
    PlatformPushSettings.objects.create(pk=1, fcm_service_account="configured")
    row = BrowserFirebaseRegistration.objects.create(
        makerspace=space, user=actor, project_id=PROJECT, fid_hmac=proof._mac("fid", PROJECT, FID),
        fid_ciphertext="sealed", active=True,
    )
    monkeypatch.setattr(views_browser_firebase, "effective",
                        lambda *_: {"configured": True, "config": {"project_id": PROJECT}})
    monkeypatch.setattr(proof, "begin", lambda **kwargs: {"challenge": kwargs["challenge"]})
    client = authenticated_client(actor)
    url = reverse("notifications:browser-firebase-challenge", kwargs={"makerspace_id": space.pk})
    device = {"project_id": PROJECT, "fid": FID}
    for _ in range(10):
        response = client.post(url, {**device, "challenge_id": str(uuid4())}, format="json")
        assert response.status_code == 200
    denied = client.post(url, {**device, "challenge_id": str(uuid4())}, format="json")
    assert (denied.status_code, denied.json()["code"]) == (429, "throttled")

    assert client.delete(url, device, format="json").status_code == 204
    row.refresh_from_db()
    assert not row.active and row.revoked_at is not None


def test_envelope_push_does_not_create_children_for_historical_devices(push_case):
    case = push_case
    for _ in range(3):
        device = PushDevice(makerspace=case.space, user=case.user, device_grant=case.grant,
                            provider=case.device.provider, environment=case.device.environment,
                            token_fingerprint=uuid4().hex, active=False)
        device.set_token("old-device-token")
        device.save()
    case.prepare()

    assert send_envelope_push(case.parent, case.rendered).accepted
    assert list(MemberPushDelivery.objects.filter(envelope_delivery=case.parent).values_list(
        "push_device_id", "status",
    )) == [(case.device.pk, "sent")]

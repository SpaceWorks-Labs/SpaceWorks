from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.integrations import notification_delivery, notification_quotas, notification_sources
from apps.integrations.messaging.legacy_probe import WHATSAPP_PROBE_DEADLINE
from apps.integrations.models_cutover import NotificationIngress
from apps.integrations.notification_providers import ProviderResult
from apps.integrations.notification_wa_meta_reference import client_reference, referenced_delivery
from tests.messaging.test_whatsapp_probe_deadline import allow_worker_target
from tests.p2_wa_meta.conftest import wa  # noqa: F401


@pytest.mark.django_db
@pytest.mark.parametrize("expiry", ["before-claim", "during-render", "during-quota-reservation", "after-callback"])
@pytest.mark.parametrize("status", ["delivered", "read"])
def test_expired_meta_retry_retains_original_callback_identity(wa, monkeypatch, expiry, status):
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    endpoint = wa.endpoint(last_inbound_at=now)
    delivery = wa.delivery(endpoint, attempt_count=1)
    deadline = now + timedelta(seconds=30 if expiry == "before-claim" else 120)
    delivery.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] = deadline.isoformat()
    delivery.envelope.save(update_fields=["routing_snapshot"])
    original_status = {
        "id": delivery.provider_id,
        "recipient_id": endpoint.destination[1:],
        "biz_opaque_callback_data": client_reference(wa.config, delivery),
    }
    response = wa.post(wa.payload("statuses", [{**original_status, "status": "failed", "errors": [{"code": 131000}]}]))
    assert (response.status_code, response.data) == (200, {"accepted": True})
    delivery.refresh_from_db()
    assert (delivery.state, delivery.last_error, delivery.retryable, delivery.attempt_count, delivery.provider_id) == (
        "retrying", "unavailable", True, 1, original_status["id"],
    )
    assert delivery.claim_until is None
    now = delivery.next_attempt_at
    assert (now > deadline) == (expiry == "before-claim")

    def render(envelope):
        nonlocal now
        if expiry == "during-render":
            now = deadline
        return {}

    def reserve(row):
        nonlocal now
        if expiry == "after-callback":
            observed_at = post_success()
            delivery.refresh_from_db()
            assert (delivery.state, delivery.last_error, delivery.retryable, delivery.attempt_count,
                    delivery.provider_id) == (status, "unavailable", False, 1, original_status["id"])
            assert int(getattr(delivery, f"{status}_at").timestamp()) == observed_at
        now = deadline
        return True

    def post_success():
        observed_at = int(now.timestamp())
        response = wa.post(wa.payload("statuses", [
            {**original_status, "status": status, "timestamp": str(observed_at)},
        ]))
        assert (response.status_code, response.data) == (200, {"accepted": True})
        return observed_at

    allow_worker_target(monkeypatch, endpoint=endpoint)
    rendering = Mock(side_effect=render)
    quota = Mock(side_effect=reserve)
    send = Mock()
    monkeypatch.setattr(notification_sources, "render", rendering)
    monkeypatch.setattr(notification_quotas, "reserve", quota)
    monkeypatch.setattr(notification_delivery, "provider_for", lambda config: SimpleNamespace(send=send))
    notification_delivery._send(delivery.pk)

    delivery.refresh_from_db()
    state, error = (status, "unavailable") if expiry == "after-callback" else ("skipped", "identity_unconfirmed")
    assert (delivery.state, delivery.last_error, delivery.retryable, delivery.attempt_count, delivery.provider_id) == (
        state, error, False, 1, original_status["id"],
    )
    assert (delivery.claim_until, delivery.next_attempt_at) == (None, None)
    assert rendering.call_count == int(expiry != "before-claim")
    assert quota.call_count == int(expiry in {"during-quota-reservation", "after-callback"})
    send.assert_not_called()

    if expiry != "after-callback":
        callback_time = post_success()
        delivery.refresh_from_db()
        assert (delivery.state, delivery.last_error, delivery.retryable, delivery.attempt_count, delivery.provider_id) == (
            status, "identity_unconfirmed", False, 1, original_status["id"],
        )
        assert int(getattr(delivery, f"{status}_at").timestamp()) == callback_time
    assert list(NotificationIngress.objects.filter(transport="canonical", configuration_id=wa.config.pk)
                .order_by("pk").values_list("state", "last_error")) == [("processed", ""), ("processed", "")]


@pytest.mark.django_db
@pytest.mark.parametrize("result, state, error", [
    (ProviderResult(True, provider_id="wamid.new"), "accepted", ""),
    (ProviderResult(False, retryable=True, error_code="rate_limited"), "retrying", "rate_limited"),
    (ProviderResult(False, ambiguous=True, error_code="timeout"), "held", "timeout"),
])
def test_meta_retry_fences_old_sent_and_accepts_old_read(wa, monkeypatch, settings, result, state, error):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    endpoint = wa.endpoint(last_inbound_at=now)
    delivery = wa.delivery(endpoint, attempt_count=1)
    delivery.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] = (now + timedelta(minutes=10)).isoformat()
    delivery.envelope.save(update_fields=["routing_snapshot"])
    original_id = delivery.provider_id
    original = {"id": original_id, "recipient_id": endpoint.destination[1:],
                "biz_opaque_callback_data": client_reference(wa.config, delivery)}

    def post(row):
        response = wa.post(wa.payload("statuses", [row]))
        assert (response.status_code, response.data) == (200, {"accepted": True})

    post({**original, "status": "failed", "errors": [{"code": 131000}]})
    delivery.refresh_from_db()
    now = delivery.next_attempt_at
    outgoing_references = []

    def send(row, rendered):
        delivery.refresh_from_db()
        assert (delivery.state, delivery.last_error, delivery.attempt_count, delivery.provider_id) == (
            "retrying", "unavailable", 1, original_id,
        )
        outgoing_references.append(client_reference(wa.config, row))
        return result

    allow_worker_target(monkeypatch, endpoint=endpoint)
    monkeypatch.setattr(notification_sources, "render", lambda envelope: {})
    monkeypatch.setattr(notification_quotas, "reserve", lambda row: True)
    monkeypatch.setattr(notification_delivery, "provider_for", lambda config: SimpleNamespace(send=send))
    notification_delivery._send(delivery.pk)
    assert [referenced_delivery(wa.config, ref) for ref in outgoing_references] == [(delivery.pk, 2)]
    timestamp = int(now.timestamp())
    post({**original, "status": "sent", "timestamp": str(timestamp)})
    delivery.refresh_from_db()
    assert (delivery.state, delivery.last_error, delivery.attempt_count, delivery.provider_id, delivery.read_at) == (
        state, error, 2, result.provider_id, None,
    )
    assert delivery.sent_at is None
    post({**original, "status": "read", "timestamp": str(timestamp)})
    delivery.refresh_from_db()
    assert (delivery.state, delivery.last_error, delivery.attempt_count, delivery.provider_id,
            delivery.claim_until, delivery.next_attempt_at) == ("read", error, 2, result.provider_id, None, None)
    assert int(delivery.read_at.timestamp()) == timestamp
    if result.accepted:
        post({**original, "id": result.provider_id, "status": "read", "timestamp": str(int(now.timestamp())),
              "biz_opaque_callback_data": outgoing_references[0]})
        delivery.refresh_from_db()
        assert (delivery.state, delivery.last_error, delivery.attempt_count, delivery.provider_id) == (
            "read", "", 2, result.provider_id,
        )


@pytest.mark.django_db
@pytest.mark.parametrize("prior_callback", [False, True], ids=["sweep-holds", "prior-attempt-delivered"])
def test_signed_read_recovers_meta_retry_after_worker_dies_before_recording_acceptance(
    wa, monkeypatch, prior_callback,
):
    class WorkerStopped(BaseException):
        pass

    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    endpoint = wa.endpoint(last_inbound_at=now)
    delivery = wa.delivery(endpoint, attempt_count=1)
    delivery.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] = (now + timedelta(hours=1)).isoformat()
    delivery.envelope.save(update_fields=["routing_snapshot"])
    original = {
        "id": delivery.provider_id, "recipient_id": endpoint.destination[1:],
        "biz_opaque_callback_data": client_reference(wa.config, delivery),
    }

    def post(status):
        response = wa.post(wa.payload("statuses", [{**status, "timestamp": str(int(now.timestamp()))}]))
        assert (response.status_code, response.data) == (200, {"accepted": True})

    post({**original, "status": "failed", "errors": [{"code": 131000}]})
    delivery.refresh_from_db()
    assert (delivery.state, delivery.last_error) == ("retrying", "unavailable")
    now = delivery.next_attempt_at
    outgoing_statuses = []
    acceptance = ProviderResult(True, provider_id="wamid.recovered")

    def send(row, rendered):
        outgoing_statuses.append({**original, "id": acceptance.provider_id, "status": "read",
                                  "biz_opaque_callback_data": client_reference(wa.config, row)})
        return acceptance

    def stop_before_saving(row, result):
        assert result == acceptance
        raise WorkerStopped

    allow_worker_target(monkeypatch, endpoint=endpoint)
    monkeypatch.setattr(notification_sources, "render", lambda envelope: {})
    monkeypatch.setattr(notification_quotas, "reserve", lambda row: True)
    monkeypatch.setattr(notification_delivery, "provider_for", lambda config: SimpleNamespace(send=send))
    with monkeypatch.context() as patch:
        patch.setattr(notification_delivery, "record_result", stop_before_saving)
        with pytest.raises(WorkerStopped):
            notification_delivery._send(delivery.pk)

    outgoing, = outgoing_statuses
    assert referenced_delivery(wa.config, outgoing["biz_opaque_callback_data"]) == (delivery.pk, 2)
    delivery.refresh_from_db()
    assert (delivery.state, delivery.last_error, delivery.attempt_count, delivery.provider_id) == (
        "retrying", "unavailable", 1, original["id"],
    )
    if prior_callback:
        post({**original, "status": "delivered"})
        state, error = "delivered", "unavailable"
    else:
        now = delivery.claim_until + timedelta(seconds=1)
        assert notification_delivery.claim(delivery.pk) is None
        state, error = "held", "unknown_provider_outcome"
    delivery.refresh_from_db()
    assert (delivery.state, delivery.last_error, delivery.attempt_count, delivery.provider_id, delivery.claim_until) == (
        state, error, 1, original["id"], None,
    )

    post(outgoing)
    delivery.refresh_from_db()
    assert (delivery.state, delivery.last_error, delivery.attempt_count, delivery.provider_id,
            delivery.retryable, delivery.claim_until, delivery.next_attempt_at) == (
        "read", error, 2, acceptance.provider_id, False, None, None,
    )
    assert int(delivery.read_at.timestamp()) == int(now.timestamp())
    assert list(NotificationIngress.objects.filter(transport="canonical", configuration_id=wa.config.pk)
                .order_by("pk").values_list("state", "last_error")) == [("processed", "")] * (2 + int(prior_callback))
